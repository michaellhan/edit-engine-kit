"""Candidate soundbites from a word-timed transcript: complete thoughts with clean, measured edges.

1. Boundaries between words: strong after sentence punctuation (. ! ?) or a pause >= LONG_PAUSE; weak after
   clause punctuation (, ; : dash), a whisper segment break or a pause >= PAUSE.
2. Candidates: every span that starts at a sentence start / after a pause and ends at a strong boundary or a
   paused weak one, MIN_S..MAX_S long. Filler words (um, uh) are dropped from both edges. Overlapping candidates
   are kept (the director chooses); `top_soundbites` de-duplicates for display / prompts.
3. Edges are refined on the source audio (RMS envelope, 5 ms hops): the cut goes in the quiet just before the
   first word's real onset and just after the last word's decay (soft consonants and tails kept, a breath or the
   neighbouring word never included), with small padding clamped to the middle of the surrounding gap. In
   continuous speech (no gap) the cut goes to the quietest point near the word edge and the bite loses 0.1
   quotability per such edge (`clean_edges`).
4. Scores 0..1: `quotability` (length, completeness, keywords, punch; minus fillers/conjunction starts/questions)
   and `intensity` (loudness vs the speaker's median, speech rate, forceful words). `ai/soundbites.py` can
   replace them with Gemini ratings. Ids are `<source stem>-<index>` over candidates sorted by time, so they are
   stable for a given transcript; the director picks soundbites BY ID and never emits timestamps.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from .media import require_binary
from .transcribe import Transcript, TWord, join_words

log = logging.getLogger(__name__)

ENV_SR = 16000
ENV_HOP_S = 0.005
ENV_WIN_HOPS = 4  # 20 ms RMS window
MIN_S, MAX_S = 1.2, 12.0
PAUSE = 0.25
LONG_PAUSE = 0.6
PAD_PRE, PAD_POST = 0.025, 0.04
SOFT_ONSET_S = 0.12  # quieter lead-in (fricatives) kept before the loud onset
SOFT_TAIL_S = 0.25  # decay / final consonant kept after the loud offset
MIN_QUIET_S = 0.05  # a dip shorter than this is inside a word (stop closure), not a gap
ENVELOPE_VERSION = 1

FILLERS = {"um", "uh", "erm", "er", "ah", "hmm", "mm", "uhm", "umm"}
CONJ_START = {"and", "but", "so", "because", "or", "then", "like"}
HEDGES = ("you know", "kind of", "sort of", "i mean", "i guess", "basically")
KEYWORDS = (
    "west", "western", "america", "american", "nation", "country", "enem", "adversar", "war", "warfight",
    "military", "soldier", "defen", "deter", "kill", "win", "winning", "best", "software", "ai", "power",
    "freedom", "democra", "values", "civiliz", "future", "world", "truth", "culture", "china", "russia",
    "weapon", "lethal", "battlefield", "palantir", "data", "mission", "fight", "fear", "scare", "superior",
    "domina", "technolog", "silicon", "valley", "build", "never", "always", "everything", "nobody", "everyone",
)
INTENSE = ("kill", "war", "destroy", "fight", "win", "enem", "adversar", "fear", "never", "hell", "absolutely",
           "crush", "domina", "scare", "terrif", "lethal", "weapon", "die", "death", "dead", "power", "hate",
           "love", "insane", "crazy", "evil", "brutal", "violent", "fuck", "shit", "damn")


class Soundbite(BaseModel):
    id: str
    path: str
    start: float  # refined cut points, absolute seconds in the source
    end: float
    text: str
    words: list[TWord] = Field(default_factory=list)  # absolute times
    duration: float
    loudness: float = 0.0  # dBFS RMS over the speech frames
    words_per_s: float = 0.0
    quotability: float = 0.0
    intensity: float = 0.0
    clean_edges: int = 2  # edges cut in a real gap (0-2); a cut inside continuous speech is not clean
    rated_by: str = "heuristic"  # "heuristic" | "gemini"
    theme: str = ""
    translation: str = ""  # English subtitle when the line is in another language (Gemini, cached)

    @property
    def score(self) -> float:
        return round(0.65 * self.quotability + 0.35 * self.intensity, 4)


# -- audio envelope ----------------------------------------------------------------------------------------

def rms_envelope_db(path: Path | str, *, cache_dir: Path | None = None) -> np.ndarray:
    """RMS level in dBFS per 5 ms hop (20 ms window) over the whole file; index i = time i * ENV_HOP_S.
    Streams the decode (an hour of interview never sits in memory); cached as .npy by source identity."""
    path = Path(path)
    cached = None
    if cache_dir is not None:
        st = path.stat()
        key = hashlib.sha1(f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}|{ENVELOPE_VERSION}".encode())
        cached = Path(cache_dir) / f"{path.stem[:40]}-{key.hexdigest()[:16]}.npy"
        if cached.exists():
            return np.load(cached)
    hop = int(ENV_HOP_S * ENV_SR)
    cmd = [require_binary("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-vn", "-ac", "1", "-ar", str(ENV_SR), "-f", "f32le", "pipe:1"]
    powers: list[np.ndarray] = []
    rest = np.zeros(0, np.float32)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(ENV_SR * 4 * 30)
            if not chunk:
                break
            x = np.concatenate([rest, np.frombuffer(chunk[: len(chunk) // 4 * 4], np.float32)])
            k = len(x) // hop * hop
            powers.append(np.mean(x[:k].astype(np.float64).reshape(-1, hop) ** 2, axis=1))
            rest = x[k:]
    p = np.concatenate(powers) if powers else np.zeros(1)
    p = np.convolve(p, np.ones(ENV_WIN_HOPS) / ENV_WIN_HOPS, mode="same")
    env = (10 * np.log10(p + 1e-10)).astype(np.float32)
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        np.save(cached, env)
    return env


def envelope_from_array(x: np.ndarray, sr: int) -> np.ndarray:
    """Same envelope from an in-memory mono signal (tests)."""
    if sr != ENV_SR:
        from scipy.signal import resample_poly

        x = resample_poly(x, ENV_SR, sr)
    hop = int(ENV_HOP_S * ENV_SR)
    k = len(x) // hop * hop
    p = np.mean(np.asarray(x[:k], np.float64).reshape(-1, hop) ** 2, axis=1)
    p = np.convolve(p, np.ones(ENV_WIN_HOPS) / ENV_WIN_HOPS, mode="same")
    return (10 * np.log10(p + 1e-10)).astype(np.float32)


# -- edge refinement ---------------------------------------------------------------------------------------

def _idx(t: float, n: int) -> int:
    return int(np.clip(round(t / ENV_HOP_S), 0, n - 1))


def _levels(env: np.ndarray, t0: float, t1: float) -> tuple[float, float]:
    """(noise floor, speech level) in dB around a span."""
    n = len(env)
    around = env[_idx(t0 - 2.0, n): _idx(t1 + 2.0, n) + 1]
    inside = env[_idx(t0, n): _idx(t1, n) + 1]
    floor = float(np.percentile(around, 10)) if len(around) else -100.0
    speech = float(np.percentile(inside, 90)) if len(inside) else floor
    return floor, max(speech, floor + 1.0)


def _thresholds(floor: float, speech: float) -> tuple[float, float]:
    rng = speech - floor
    lo = floor + max(4.0, 0.25 * rng)  # below = silence
    hi = max(lo + 1.0, speech - min(18.0, 0.55 * rng))  # above = voiced speech
    return lo, hi


def _edges(loud: np.ndarray, a: int, b: int, rising: bool) -> list[tuple[int, float]]:
    """Rising (silence->voice) or falling (voice->silence) edges in [a, b] with the length (s, capped at 0.3)
    of the non-voiced run on their silent side; runs shorter than MIN_QUIET_S (stop closures) are skipped."""
    n = len(loud)
    cap = int(0.3 / ENV_HOP_S)
    out = []
    for k in range(max(1, a), min(b, n - 1) + 1):
        if rising and loud[k] and not loud[k - 1]:
            side = loud[max(0, k - cap):k][::-1]
        elif not rising and loud[k - 1] and not loud[k]:
            side = loud[k:k + cap]
        else:
            continue
        run = int(np.argmax(side)) if side.any() else len(side)
        if run * ENV_HOP_S >= MIN_QUIET_S or (rising and k - run <= 0) or (not rising and k + run >= n):
            out.append((k, run * ENV_HOP_S))
    return out


def _pick(cands: list[tuple[int, float]], t: float) -> int:
    """The edge closest to whisper's time, preferring real pauses over short dips (which may be inside a word)."""
    return min(cands, key=lambda c: abs(c[0] * ENV_HOP_S - t) + (0.08 if c[1] < 0.15 else 0.0))[0]


def refine_start(env: np.ndarray, t0: float, floor: float, speech: float, prev_end: float | None = None) -> float:
    """Cut point before a span whose first word whisper places at t0 (`prev_end`: whisper end of the word
    before, which bounds the search so the previous phrase's onset is never chosen)."""
    n = len(env)
    lo, hi = _thresholds(floor, speech)
    loud, quiet = env > hi, env < lo
    a = _idx(max(t0 - 0.35, (prev_end - 0.1) if prev_end is not None else -1.0), n)
    b = _idx(t0 + 0.3, n)
    cands = _edges(loud, a, b, True)
    if not cands:
        if loud[a:b + 1].all():  # continuous speech: the quietest point near t0, no padding possible
            w0, w1 = _idx(t0 - 0.15, n), _idx(t0 + 0.03, n)
            return (w0 + int(np.argmin(env[w0:w1 + 1]))) * ENV_HOP_S
        cands = _edges(loud, a, _idx(t0 + 0.7, n), True) or [(_idx(t0, n), 0.0)]
    onset = _pick(cands, t0)
    # Walk back over the quieter lead-in (fricatives) while above silence, at most SOFT_ONSET_S.
    k, limit = onset, max(0, onset - int(SOFT_ONSET_S / ENV_HOP_S))
    while k - 1 >= limit and not quiet[k - 1]:
        k -= 1
    sound_start = k
    # Start of the silence before it (end of the previous voice), to keep the cut inside the gap.
    j = sound_start
    while j - 1 >= 0 and not loud[j - 1] and (sound_start - j) * ENV_HOP_S < 1.0:
        j -= 1
    return max(0.0, sound_start * ENV_HOP_S - PAD_PRE, (j + sound_start) / 2 * ENV_HOP_S)


def refine_end(env: np.ndarray, t1: float, floor: float, speech: float, next_start: float | None = None) -> float:
    """Cut point after a span whose last word whisper ends at t1 (`next_start`: whisper start of the next word)."""
    n = len(env)
    lo, hi = _thresholds(floor, speech)
    loud, quiet = env > hi, env < lo
    a = _idx(t1 - 0.3, n)
    b = _idx(min(t1 + 0.35, (next_start + 0.1) if next_start is not None else 1e9), n)
    cands = _edges(loud, a, b, False)
    if not cands:
        if loud[a:b + 1].all():
            w0, w1 = _idx(t1 - 0.03, n), _idx(t1 + 0.15, n)
            return (w0 + int(np.argmin(env[w0:w1 + 1]))) * ENV_HOP_S
        cands = _edges(loud, _idx(t1 - 0.7, n), b, False) or [(_idx(t1, n), 0.0)]
    offset = _pick(cands, t1)
    k, limit = offset, min(n - 1, offset + int(SOFT_TAIL_S / ENV_HOP_S))
    while k < limit and not quiet[k]:
        k += 1
    sound_end = k
    j = sound_end
    while j < n - 1 and not loud[j] and (j - sound_end) * ENV_HOP_S < 1.0:
        j += 1
    return min((n - 1) * ENV_HOP_S, sound_end * ENV_HOP_S + PAD_POST, (sound_end + j) / 2 * ENV_HOP_S)


STRETCH_S = 0.9  # a whisper word longer than this may have been stretched back over the silence before it
STRETCH_PAUSE_S = 0.25  # ... when its span holds a pause at least this long before the voice starts


def settle_stretched(env: np.ndarray, words) -> list[tuple[str, float, float]]:
    """Whisper stretches a word that follows silence (or a score, or effects) back over that silence: The
    Batman's "I'm" came back as 58.20-60.04 s, a 0.25 s word said at 59.7 s, so the card dropped it (its middle
    fell before the span) or started on the fight noise before it. A word longer than STRETCH_S whose span holds
    a pause of STRETCH_PAUSE_S or more before voice starts again gets its start moved to that last onset,
    measured on the source audio. `words`: (text, start, end); returns the same shape, others unchanged."""
    n = len(env) if env is not None else 0
    out = []
    for text, s, e in words:
        if e - s > STRETCH_S and n > 1:
            floor, speech = _levels(env, s, e)
            lo, hi = _thresholds(floor, speech)
            loud, quiet = env > hi, env < lo
            cands = [k for k, run in _edges(loud, _idx(s, n), _idx(e - 0.08, n), True)
                     if run >= STRETCH_PAUSE_S - 1e-9]
            if cands:
                k, limit = cands[-1], max(0, cands[-1] - int(SOFT_ONSET_S / ENV_HOP_S))
                while k - 1 >= limit and not quiet[k - 1]:  # keep a soft lead-in (fricative) before the onset
                    k -= 1
                s = max(s, round(k * ENV_HOP_S - PAD_PRE, 3))
        out.append((text, s, e))
    return out


KEEP_INSIDE_S = 0.1  # a line's last word that starts this far inside a fit window is kept whole
WHISPER_EDGE_S = 0.04  # the measured cut may sit at most this far inside whisper's word boundary
_RUN_ON = CONJ_START | FILLERS | {"a", "an", "the", "to", "of", "in", "on", "at", "for", "with", "i", "my", "your",
                                  "his", "her", "their", "our", "it's", "i'm", "you", "we", "they", "he", "she",
                                  "is", "are", "was", "were", "be", "that", "which", "who", "if", "when", "as"}


def _ends_line(w, nxt) -> bool:
    """The word closes a line: whisper punctuates it (. ! ? , ; :), or it is a content word followed by a pause
    (a run-on 'and', 'the', 'I' never closes one)."""
    text = str(w[0]).strip()
    if text[-1:] in ".!?;:,":
        return True
    if _norm(text) in _RUN_ON:
        return False
    return nxt is None or nxt[1] - w[2] >= PAUSE


def voice_envelope(env: np.ndarray, path: Path | str, start: float, end: float, cache_dir: Path) -> np.ndarray:
    """`env` (rms_envelope_db of `path`) with [start - 2.5 s, end + 2.5 s] measured on the isolated voice
    (voice.isolated_voice: demucs vocals, or the source itself when its bed is already quiet). Under a roaring
    crowd, a score or a studio the words' edges are found on the speech alone: gladiator's shouted
    "entertained?!" ran on under the crowd past whisper's end, and the full mix never fell quiet to show it.
    Used for spans that are heard voice-only (voice_only, or an intro's ending crossfaded to the voice)."""
    from .voice import isolated_voice

    if env is None or len(env) < 2:
        return env
    n = len(env)
    a = max(0.0, start - 2.5)
    i0 = _idx(a, n)
    b = min((n - 1) * ENV_HOP_S, end + 2.5)
    if b - a < 0.2:
        return env
    try:
        x = isolated_voice(path, i0 * ENV_HOP_S, b - i0 * ENV_HOP_S, cache_dir, sr=ENV_SR)
    except Exception as exc:  # noqa: BLE001 - measuring on the mix is the fallback, never a failure
        log.warning("voice envelope failed for %s (%s); the mix is measured", Path(path).name, exc)
        return env
    sub = envelope_from_array(np.asarray(x, np.float32), ENV_SR)
    out = env.copy()
    k = min(len(sub), n - i0)
    out[i0:i0 + k] = sub[:k]
    return out


def clean_span(env: np.ndarray, words, start: float, end: float, *, fit: bool = False,
               lead: float | None = None, tail: float | None = None,
               skip: set[str] | frozenset[str] = frozenset(),
               report: list[str] | None = None) -> tuple[float, float]:
    """A spoken span's cut points moved into the quiet between words, measured on the source audio (the user,
    2026-11-29: intro cuts a "tiny bit too long sometimes clip the last half of last word"). Whisper's word
    times are off by up to ~0.2 s, so a fixed tail after its last word, or a hand-set end, can run into the next
    word and cut it in half, or stop before the last word has decayed. Here the end never falls before the last
    word's decay (refine_end) nor past the next word's onset (refine_start of that word); the start mirrors it.

    `words`: (text, start, end) whisper words around the span, with context either side (the neighbours).
    Hand-set span (fit False): start / end stay where they fall in a gap and move out of any word they cut
    (a word cut before its middle is kept whole, one cut after it is left out).
    fit True (story fit_words): [start, end] is a search window; the cut hugs its first and last word
    (measured edges), or holds `lead` / `tail` seconds around them (whisper time) as far as the gap and the
    window allow.
    `skip`: normalised words fit leaves off the edges (they still count as neighbours).
    `report`: gets a line when a hand-set edge sat on sound whisper never transcribed (a missed word)."""
    ws = sorted((w for w in words if str(w[0]).strip() and w[2] >= w[1]), key=lambda w: w[1])
    idx = [i for i, w in enumerate(ws)
           if start <= (w[1] + w[2]) / 2 < end and not (fit and _norm(str(w[0])) in skip)]
    if idx and idx[-1] + 1 < len(ws):
        # the line's last word, begun inside the window, is said whole: lee-kuan-yew's "blood spilled." came
        # back from whisper as 92.96-93.44 with the window ending at 93.10, so its midpoint fell outside and the
        # intro was cut at its onset ("intro clip cut off ... make sure this never happens again", 2026-11-30)
        w = ws[idx[-1] + 1]
        if w[1] <= end - KEEP_INSIDE_S and _ends_line(w, ws[idx[-1] + 2] if idx[-1] + 2 < len(ws) else None) \
                and _norm(str(w[0])) not in skip:
            idx.append(idx[-1] + 1)
    if not idx or len(env) < 2:
        return start, end
    i0, i1 = idx[0], idx[-1]
    first, last = ws[i0], ws[i1]
    prev = ws[i0 - 1] if i0 > 0 else None
    nxt = ws[i1 + 1] if i1 + 1 < len(ws) else None
    floor, speech = _levels(env, first[1], last[2])
    # Measuring only ever widens the words: with no clean onset before a soft first word (a music bed, a dub)
    # the nearest rising edge can be the SECOND word's, which dropped "You're" from an intro (2026-11-29). So
    # the cut never starts after whisper's first word nor ends before its last; the neighbours bound the rest.
    word_start = min(first[1], refine_start(env, first[1], floor, speech, prev[2] if prev else None))
    word_end = max(last[2], refine_end(env, last[2], floor, speech, nxt[1] if nxt else None))
    lo = refine_end(env, prev[2], floor, speech, first[1]) if prev else 0.0  # the previous word's sound ends
    hi = refine_start(env, nxt[1], floor, speech, last[2]) if nxt else math.inf  # the next word's sound starts
    # In unbroken sound (a studio, a crowd) the quietest point "between" two words can be a dip inside the
    # last one: avdija's "anybody" (whisper 100.18-100.50) was cut at 100.36. Whisper's own boundary bounds
    # the measurement, so the cut never lands before it says the last word ends (nor after the first starts).
    if nxt:
        hi = max(hi, min(last[2], nxt[1]) - WHISPER_EDGE_S)
    if prev:
        lo = min(lo, max(first[1], prev[2]) + WHISPER_EDGE_S)
    if fit:  # a lead / tail hold stays inside the spec's window; only a word itself may reach past it
        want_start = word_start if lead is None else max(start, first[1] - lead)
        want_end = word_end if tail is None else min(end, last[2] + tail)
    else:
        want_start, want_end = start, end
    s = max(0.0, lo, min(want_start, word_start))
    e = min(hi, max(want_end, word_end))
    if not fit:
        # a hand-set edge on sound whisper never transcribed: kill-bill's outro "...You stay right where you
        # are." came back without "you are", so no next word bounded the cut and the end at 487.8 split "you"
        # (2026-11-30). The end moves back into the quiet before that sound, the start forward past it.
        e2 = _before_untranscribed(env, word_end, e, floor, speech)
        s2 = _after_untranscribed(env, word_start, s, floor, speech)
        if report is not None and e2 < e - 0.02:
            report.append(f"the end {e:.2f} fell on sound whisper didn't transcribe (from "
                          f"{_untranscribed_onset(env, word_end, e, floor, speech):.2f}, a missed word?): cut "
                          f"back to the quiet at {e2:.2f}; if it is speech, move the end past it")
        if report is not None and s2 > s + 0.02:
            report.append(f"the start {s:.2f} fell on sound whisper didn't transcribe (a missed word?): moved "
                          f"to the quiet at {s2:.2f}; if it is speech, move the start before it")
        s, e = s2, e2
    if e - s < 0.05:
        return start, end
    return round(s, 3), round(e, 3)


def _loud_at(env: np.ndarray, t: float, hi: float) -> bool:
    n = len(env)
    return bool((env[_idx(t - 0.02, n): _idx(t + 0.02, n) + 1] > hi).any())


def _untranscribed_onset(env: np.ndarray, word_end: float, e: float, floor: float, speech: float) -> float:
    """Onset (s) of the last sound that starts after `word_end` and is still sounding at `e`, else e."""
    n = len(env)
    lo, hi = _thresholds(floor, speech)
    if e - word_end < 2 * MIN_QUIET_S or not _loud_at(env, e, hi):
        return e
    edges = _edges(env > hi, _idx(word_end, n), _idx(e, n), True)
    return edges[-1][0] * ENV_HOP_S if edges else e


def _before_untranscribed(env: np.ndarray, word_end: float, e: float, floor: float, speech: float) -> float:
    """A cut at `e` inside voiced sound that began after the last transcribed word (`word_end`, its measured
    decay) moves back into the quiet before that sound, never before word_end."""
    onset = _untranscribed_onset(env, word_end, e, floor, speech)
    if onset >= e:
        return e
    return max(word_end, min(e, refine_start(env, onset, floor, speech, word_end)))


def _after_untranscribed(env: np.ndarray, word_start: float, s: float, floor: float, speech: float) -> float:
    """Mirror of _before_untranscribed for a start inside voiced sound that ends before the first word."""
    n = len(env)
    lo, hi = _thresholds(floor, speech)
    if word_start - s < 2 * MIN_QUIET_S or not _loud_at(env, s, hi):
        return s
    edges = _edges(env > hi, _idx(s, n), _idx(word_start, n), False)
    if not edges:
        return s
    return min(word_start, max(s, refine_end(env, edges[0][0] * ENV_HOP_S, floor, speech, word_start)))


# -- candidates --------------------------------------------------------------------------------------------

def _norm(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def _boundaries(words: list[TWord], seg_breaks: set[int]) -> list[str]:
    """Boundary kind after each word: 'strong' | 'weak' | ''. The last word is 'strong'."""
    out = []
    for i, w in enumerate(words):
        if i == len(words) - 1:
            out.append("strong")
            continue
        gap = words[i + 1].start - w.end
        t = w.text.rstrip("\"'”’)")
        if t.endswith((".", "!", "?")) or gap >= LONG_PAUSE:
            out.append("strong")
        elif t.endswith((",", ";", ":", "—", "–", "-")) or gap >= PAUSE or i in seg_breaks:
            out.append("weak")
        else:
            out.append("")
    return out


def _segment_breaks(tr: Transcript) -> set[int]:
    ends = {round(s.end, 2) for s in tr.segments}
    return {i for i, w in enumerate(tr.words) if round(w.end, 2) in ends}


def _score(text: str, words: list[TWord], duration: float, starts_sentence: bool, loud_rel: float,
           wps: float, keywords: tuple[str, ...]) -> tuple[float, float]:
    toks = [_norm(w.text) for w in words]
    toks = [t for t in toks if t]
    low = " " + " ".join(toks) + " "
    if duration < 3.0:
        dur = 0.4 + 0.6 * (duration - MIN_S) / (3.0 - MIN_S)
    elif duration <= 8.0:
        dur = 1.0
    else:
        dur = 1.0 - 0.5 * (duration - 8.0) / (MAX_S - 8.0)
    end_char = text.rstrip("\"'”’)")[-1:] if text else ""
    ends = 0.5 if end_char in ".!" else 0.3 if end_char == "?" else 0.1 if end_char in ",;:" else 0.0
    complete = (0.5 if starts_sentence else 0.15) + ends
    kw_hits = sum(1 for t in toks if any(t.startswith(k) for k in keywords))
    kw = min(1.0, kw_hits / 4.0)
    sentences = max(1, len(re.findall(r"[.!?]", text)))
    punch = 1.0 if len(toks) / sentences <= 12 else 0.6 if len(toks) / sentences <= 20 else 0.3
    if "!" in text:
        punch = min(1.0, punch + 0.3)
    person = 0.05 if any(t in ("we", "i", "our", "my", "us") for t in toks) else 0.0
    pen = 0.0
    if toks and toks[0] in CONJ_START:
        pen += 0.15
    pen += min(0.3, 0.1 * sum(low.count(f" {h} ") for h in HEDGES) + 0.1 * sum(t in FILLERS for t in toks))
    if end_char == "?":
        pen += 0.12  # often the interviewer
    probs = [w.prob for w in words]
    if probs and float(np.mean(probs)) < 0.6:
        pen += 0.3
    if len(set(toks)) < 0.6 * len(toks) and len(toks) > 5:
        pen += 0.15  # repetitive / stuttering
    pen += 0.05 * max(0, sentences - 2)  # three-plus sentences is a passage, not a line
    quot = 0.25 * dur + 0.25 * complete + 0.25 * kw + 0.15 * punch + person - pen
    intense_hits = sum(1 for t in toks if any(t.startswith(k) for k in INTENSE))
    loud_s = float(np.clip((loud_rel + 6.0) / 12.0, 0, 1))
    wps_s = float(np.clip((wps - 2.0) / 2.5, 0, 1))
    inten = 0.45 * loud_s + 0.25 * wps_s + 0.30 * min(1.0, intense_hits / 2.0) + (0.1 if "!" in text else 0.0)
    return float(np.clip(quot, 0, 1)), float(np.clip(inten, 0, 1))


def extract_soundbites(tr: Transcript, *, env: np.ndarray | None = None, cache_dir: Path | None = None,
                       keywords: tuple[str, ...] | list[str] = (), min_s: float = MIN_S,
                       max_s: float = MAX_S) -> list[Soundbite]:
    """All candidate soundbites of a transcript, sorted by time, with refined edges and heuristic scores.
    `env` (from `rms_envelope_db`) is computed from tr.path when not given."""
    words = [w for w in tr.words if w.text.strip() and w.end > w.start - 1e-6]
    if not words:
        return []
    if env is None:
        env = rms_envelope_db(tr.path, cache_dir=cache_dir)
    kws = tuple(KEYWORDS) + tuple(k.lower() for k in keywords)
    bounds = _boundaries(words, _segment_breaks(tr))
    n = len(words)
    voiced = [env[_idx(w.start, len(env)): _idx(w.end, len(env)) + 1] for w in words]
    median_speech = float(np.median(np.concatenate(voiced))) if voiced else -30.0

    def start_ok(i: int) -> bool:
        return i == 0 or bounds[i - 1] == "strong" or words[i].start - words[i - 1].end >= PAUSE

    def end_ok(j: int) -> bool:
        return bounds[j] == "strong" or (bounds[j] == "weak" and (j == n - 1 or words[j + 1].start - words[j].end >= PAUSE))

    spans: set[tuple[int, int, bool]] = set()
    for s in range(n):
        if not start_ok(s):
            continue
        s2 = s
        while s2 < n and _norm(words[s2].text) in FILLERS:
            s2 += 1
        for j in range(s2, n):
            dur = words[j].end - words[s2].start
            if dur > max_s + 0.5:
                break
            if not end_ok(j):
                continue
            j2 = j
            while j2 > s2 and _norm(words[j2].text) in FILLERS:
                j2 -= 1
            spans.add((s2, j2, s == 0 or bounds[s - 1] == "strong"))

    stem = Path(tr.path).stem
    raw: list[Soundbite] = []
    for s, j, sentence_start in sorted(spans):
        ws = words[s:j + 1]
        floor, speech = _levels(env, ws[0].start, ws[-1].end)
        start = refine_start(env, ws[0].start, floor, speech, words[s - 1].end if s > 0 else None)
        end = refine_end(env, ws[-1].end, floor, speech, words[j + 1].start if j + 1 < n else None)
        # Never cut into the neighbouring words' audio (as whisper places them).
        if s > 0:
            start = max(start, min(words[s - 1].end, ws[0].start - 0.01))
        if j + 1 < n:
            end = min(end, max(words[j + 1].start, ws[-1].end + 0.01))
        if end <= start:
            start, end = ws[0].start, ws[-1].end
        dur = end - start
        if not (min_s <= dur <= max_s):
            continue
        # Measuring only widens the words (as in clean_span): under a trailer's score the mix never falls quiet,
        # and F1's "...A thousand times." (whisper 121.16-121.58) was cut at 121.49, clipping the last word of
        # the intro ("INTRO CLIP GETTING CUT OFF ... NEVER DO THAT AGAIN", 2026-11-30). Widened after the length
        # filter, so the candidate set, and with it every bite id a saved design names, stays the same.
        start, end = min(start, ws[0].start), max(end, ws[-1].end)
        dur = end - start
        text = join_words(w.text for w in ws)
        a, b = _idx(start, len(env)), _idx(end, len(env))
        seg = env[a:b + 1]
        sp = seg[seg > speech - 20] if len(seg) else seg
        loud = float(10 * np.log10(np.mean(10 ** (sp / 10)))) if len(sp) else float(np.max(seg, initial=-100))
        wps = len(ws) / max(dur, 1e-3)
        sentence_start = sentence_start and (text[:1].isupper() or text[:1].isdigit())
        q, it = _score(text, ws, dur, sentence_start, loud - median_speech, wps, kws)
        mid = (floor + speech) / 2
        clean = int(env[_idx(start, len(env))] < mid) + int(env[_idx(end, len(env))] < mid)
        q = max(0.0, q - 0.1 * (2 - clean))
        raw.append(Soundbite(id="", path=str(tr.path), start=round(start, 3), end=round(end, 3), text=text,
                             words=list(ws), duration=round(dur, 3), loudness=round(loud, 2),
                             words_per_s=round(wps, 2), quotability=round(q, 4), intensity=round(it, 4),
                             clean_edges=clean))
    raw.sort(key=lambda b: (b.start, b.end))
    for i, b in enumerate(raw):
        b.id = f"{stem}-{i:04d}"
    return raw


def overlap(a: Soundbite, b: Soundbite) -> float:
    """Overlap as a fraction of the shorter bite."""
    inter = min(a.end, b.end) - max(a.start, b.start)
    return max(0.0, inter) / max(1e-6, min(a.duration, b.duration))


def top_soundbites(bites: list[Soundbite], n: int = 15, max_overlap: float = 0.25) -> list[Soundbite]:
    """Best `n` by score with overlapping alternatives suppressed (greedy NMS)."""
    out: list[Soundbite] = []
    for b in sorted(bites, key=lambda b: (-b.score, b.id)):
        if all(b.path != o.path or overlap(b, o) <= max_overlap for o in out):
            out.append(b)
            if len(out) >= n:
                break
    return out


def to_dialogue(bite: Soundbite, at_frame: int, **kw):
    """A DialoguePiece playing `bite` from `at_frame` (kw: gain_db, duck_db, reverb)."""
    from .edl import DialoguePiece

    return DialoguePiece(path=bite.path, src_start=bite.start, src_end=bite.end, at_frame=at_frame, **kw)


def soundbites_for(path: Path | str, *, cache_dir: Path, client=None, topic: str | None = None,
                   keywords: tuple[str, ...] | list[str] = (), prompt: str | None = None) -> list[Soundbite]:
    """Transcribe (cached) + extract + optionally rate with Gemini (`client`, cached and budgeted)."""
    from .transcribe import transcribe

    cache_dir = Path(cache_dir)
    tr = transcribe(path, cache_dir=cache_dir / "transcripts", prompt=prompt)
    bites = extract_soundbites(tr, cache_dir=cache_dir / "envelopes", keywords=keywords)
    if client is not None:
        from .ai.soundbites import rate_soundbites

        rate_soundbites(bites, client, topic=topic or "")
        if tr.language not in ("", "en"):
            from .ai.soundbites import translate_soundbites

            translate_soundbites(bites, client, topic=topic or "")
    return bites

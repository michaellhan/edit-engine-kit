"""Word-timed transcripts of speech sources with mlx-whisper (local, Apple-silicon GPU; faster-whisper elsewhere).

`transcribe(path, cache_dir=...)` extracts the audio with ffmpeg (16 kHz mono), runs whisper large-v3-turbo with
word timestamps and returns a `Transcript` whose times are absolute seconds in the source file (also when a
`start`/`end` span is transcribed). Results are cached as JSON under `cache_dir` keyed by the source identity
(path + size + mtime), the span, the model and the prompt. The model downloads on first use (~1.6 GB).
A span request (story captions, fit_words) is cut from a cached whole-file transcript of the same source when one
exists (`create` transcribes whole speech files with SPEECH_PROMPT), so it needs no whisper call: on 2026-11-29 a
7 s caption span waited 35 min in the Mac mini's heavy queue behind whole renders although the file was already
transcribed.

Transcribing a long interview is a long GPU/CPU job: callers run it under `heavy`, one file at a time.
Where mlx can't run (the friend kit on Windows, Linux, Intel Macs) faster-whisper runs the same model (large-v3-turbo)
with the same options on the CPU (`_whisper_faster`); its results have mlx-whisper's shape, so the cache and
from_whisper are shared.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
import sys
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field, model_validator

log = logging.getLogger(__name__)

MODEL = "mlx-community/whisper-large-v3-turbo"
WHISPER_SR = 16000
TRANSCRIBE_VERSION = 1
SPEECH_PROMPT = "Alex Karp, Palantir, Peter Thiel, AIP, Gotham, Foundry."  # create's whole-file transcripts
FULL_PROMPTS = (None, SPEECH_PROMPT)  # whole-file transcripts a span may be cut from (besides its own prompt)
# MLX keeps every GPU buffer it frees in a cache for reuse, by default up to the whole memory limit, and mlx-whisper
# keeps the model loaded for the life of the process. A create job that transcribed a few files then held 8.1 GB of
# Metal buffers for hours of rendering (2026-11-29), and two such jobs filled this 16 GB Mac. So the cache is capped,
# and after each transcription the model is dropped and the cache emptied: a reload costs a second or two per file.
MLX_CACHE_LIMIT = 256 * 2**20


def _release_mlx() -> None:
    """Give MLX's GPU memory back to macOS: drop mlx-whisper's loaded model and empty MLX's buffer cache."""
    import gc
    import sys

    import mlx.core as mx

    # sys.modules, not an import: the real package has loaded its submodule by now, and a test stub has none
    holder = getattr(sys.modules.get("mlx_whisper.transcribe"), "ModelHolder", None)
    if holder is not None:
        holder.model = None
        holder.model_path = None
    gc.collect()
    mx.clear_cache()


_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef\u3000-\u303f]")
_CJK_BREAK = "。、！？!?,.…"
_CJK_GLUE = "ーぁぃぅぇぉっゃゅょァィゥェォッャュョ゛゜"
CJK_WORD_CHARS = 6  # whisper emits Japanese / Chinese a character or two per token; captions want words


def is_cjk(text: str) -> bool:
    """Text written without spaces between words (Japanese, Chinese, Korean syllables, fullwidth forms)."""
    t = text.strip()
    return bool(t) and not re.search(r"[A-Za-z]", t) and bool(_CJK.search(t))


def _katakana(ch: str) -> bool:
    return "\u30a0" <= ch <= "\u30ff"


def join_words(tokens) -> str:
    """Join word tokens with spaces, except between two CJK tokens (no spaces in those scripts)."""
    out = ""
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        glue = len(tok) > 1 and tok[0] in "-.'’" and tok[1].isalnum() and out[-1:].isalnum()  # "two -week", "U .S."
        out += tok if not out or glue or (is_cjk(out[-1]) and is_cjk(tok[0])) else " " + tok
    return out


class TWord(BaseModel):
    text: str  # punctuation attached as whisper emits it ("world.")
    start: float  # absolute seconds in the source
    end: float
    prob: float = 1.0


class TSegment(BaseModel):
    text: str
    start: float
    end: float
    avg_logprob: float = 0.0
    no_speech_prob: float = 0.0


class Transcript(BaseModel):
    path: str
    language: str = ""
    model: str = MODEL
    start: float = 0.0  # transcribed span (absolute seconds)
    end: float | None = None
    segments: list[TSegment] = Field(default_factory=list)
    words: list[TWord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cjk_words(self) -> Transcript:
        self.words = merge_cjk(self.words)
        return self

    @property
    def text(self) -> str:
        return join_words(s.text for s in self.segments)


def merge_cjk(words: list[TWord]) -> list[TWord]:
    """Merge whisper's per-character CJK tokens into short words (up to CJK_WORD_CHARS, breaking after
    punctuation) so captions show readable units rather than single characters spaced apart."""
    out: list[TWord] = []
    for w in words:
        prev = out[-1] if out else None
        a, b = (prev.text.strip() if prev else ""), w.text.strip()
        glued = bool(b) and b[0] in _CJK_GLUE  # a long-vowel mark / small kana never starts a word
        if (prev is not None and is_cjk(a) and is_cjk(b) and a[-1] not in _CJK_BREAK
                and (glued or (_katakana(a[-1]) == _katakana(b[0]) and len(a) + len(b) <= CJK_WORD_CHARS))):
            out[-1] = TWord(text=prev.text.strip() + w.text.strip(), start=prev.start, end=w.end,
                            prob=min(prev.prob, w.prob))
        else:
            out.append(w)
    return out


def _cache_key(path: Path, start: float | None, end: float | None, model: str, prompt: str | None) -> str:
    st = path.stat()
    raw = json.dumps([str(path.resolve()), st.st_size, int(st.st_mtime), start, end, model, prompt,
                      TRANSCRIBE_VERSION])
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def extract_audio(path: Path, start: float | None = None, end: float | None = None) -> np.ndarray:
    """16 kHz mono float32 of [start, end) of any audio/video file."""
    from .mixer import decode

    s = float(start or 0.0)
    dur = None if end is None else max(0.0, end - s)
    return decode(path, start=s, duration=dur, sr=WHISPER_SR, channels=1)[:, 0]


def model_cached(model: str = MODEL) -> bool:
    """True when the whisper weights are already in the Hugging Face cache (no download needed)."""
    hub = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub")
    snaps = hub / ("models--" + model.replace("/", "--")) / "snapshots"
    if not snaps.is_dir():
        return False
    return any(snaps.glob("*/*.safetensors")) or any(snaps.glob("*/*.npz"))


def from_whisper(result: dict, *, path: str, offset: float, end: float | None, model: str) -> Transcript:
    """Convert an mlx-whisper result dict (times relative to the extracted audio) to a Transcript."""
    segs, words = [], []
    for s in result.get("segments", []):
        text = (s.get("text") or "").strip()
        if not text:
            continue
        segs.append(TSegment(text=text, start=round(s["start"] + offset, 3), end=round(s["end"] + offset, 3),
                             avg_logprob=float(s.get("avg_logprob", 0.0)),
                             no_speech_prob=float(s.get("no_speech_prob", 0.0))))
        for w in s.get("words", []) or []:
            wt = (w.get("word") or "").strip()
            if not wt:
                continue
            words.append(TWord(text=wt, start=round(w["start"] + offset, 3), end=round(w["end"] + offset, 3),
                               prob=round(float(w.get("probability", 1.0)), 3)))
    words.sort(key=lambda w: (w.start, w.end))
    return Transcript(path=path, language=result.get("language") or "", model=model, start=offset, end=end,
                      segments=segs, words=words)


def transcribe(path: Path | str, *, cache_dir: Path, start: float | None = None, end: float | None = None,
               model: str = MODEL, prompt: str | None = None, language: str | None = None) -> Transcript:
    """Word-timed transcript of `path` (optionally only [start, end) seconds), cached.

    `prompt` (whisper initial prompt) helps with names, e.g. "Alex Karp, Palantir."; `language` None = detect."""
    path = Path(path)
    cache_dir = Path(cache_dir)
    key = _cache_key(path, start, end, model, prompt)
    cached = cache_dir / f"{path.stem[:40]}-{key}.json"
    if cached.exists():
        try:
            return Transcript.model_validate_json(cached.read_text())
        except ValueError:
            log.warning("ignoring unreadable transcript cache %s", cached)
    tr = None
    if start is not None or end is not None:
        tr = _span_of_full(path, cache_dir, start, end, model, prompt)
    if tr is not None:
        _write(cached, tr)  # the span stays as cut, even if the whole-file entry changes later
        return tr
    audio = extract_audio(path, start, end)
    from . import remote

    result = remote.whisper(audio, model=model, prompt=prompt, language=language, label=path.stem[:40])
    if result is None:  # remote off, or this Mac was asked to run it (remote.local_ok)
        result = _whisper_local(audio, path=path, model=model, prompt=prompt, language=language)
    tr = from_whisper(result, path=str(path), offset=float(start or 0.0), end=end, model=model)
    _write(cached, tr)
    return tr


def _write(cached: Path, tr: Transcript) -> None:
    cached.parent.mkdir(parents=True, exist_ok=True)
    tmp = cached.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(tr.model_dump_json(indent=1))
    tmp.replace(cached)


def _span_of_full(path: Path, cache_dir: Path, start: float | None, end: float | None, model: str,
                  prompt: str | None) -> Transcript | None:
    """[start, end) cut from a cached whole-file transcript of the same source (same identity, model and version;
    its own prompt first, then FULL_PROMPTS), or None. Words and segments overlapping the span are kept whole,
    as whisper would have heard them with context."""
    s0 = float(start or 0.0)
    s1 = float("inf") if end is None else float(end)
    for p in dict.fromkeys((prompt, *FULL_PROMPTS)):
        f = cache_dir / f"{path.stem[:40]}-{_cache_key(path, None, None, model, p)}.json"
        if not f.exists():
            continue
        try:
            full = Transcript.model_validate_json(f.read_text())
        except ValueError:
            continue
        keep = [w for w in full.words if w.end > s0 and w.start < s1]
        segs = [g for g in full.segments if g.end > s0 and g.start < s1]
        log.info("transcript span %.2f-%s of %s cut from its whole-file transcript (no whisper)", s0,
                 "end" if end is None else f"{s1:.2f}", path.name)
        return Transcript(path=str(path), language=full.language, model=model, start=s0, end=end,
                          segments=segs, words=keep)
    return None


def mlx_ok() -> bool:
    """mlx-whisper runs here (Apple silicon); elsewhere faster-whisper does."""
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _whisper_local(audio: np.ndarray, *, path: Path, model: str, prompt: str | None, language: str | None) -> dict:
    """mlx-whisper on this Mac. tools/remote/whisper.py runs the same call on the Mac mini: keep them in step."""
    if not mlx_ok():
        return _whisper_faster(audio, path=path, model=model, prompt=prompt, language=language)
    import mlx.core as mx
    import mlx_whisper  # heavy import (mlx); only when we actually transcribe

    log.info("transcribing %s (%.0f s) with %s", path.name, len(audio) / WHISPER_SR, model)
    mx.set_cache_limit(MLX_CACHE_LIMIT)
    try:
        return mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=model,
            word_timestamps=True,
            condition_on_previous_text=False,  # avoids repetition loops on long interviews
            hallucination_silence_threshold=2.0,
            initial_prompt=prompt,
            language=language,
            verbose=None,
        )
    finally:
        _release_mlx()


# faster-whisper names for the mlx models (same weights, CTranslate2 format); other names pass through
FASTER_MODELS = {"mlx-community/whisper-large-v3-turbo": "large-v3-turbo"}
_faster: dict[tuple[str, str], object] = {}  # one loaded model per process (CPU memory, freed at exit)


def _whisper_faster(audio: np.ndarray, *, path: Path, model: str, prompt: str | None, language: str | None) -> dict:
    """faster-whisper where mlx can't run: the same model and options as _whisper_local, greedy like mlx-whisper,
    int8 on the CPU with half the cores (EDIT_ENGINE_WHISPER_DEVICE=cuda for an NVIDIA GPU with CUDA 12 + cuDNN 9).
    Returns mlx-whisper's result shape. The model downloads on first use (~1.6 GB)."""
    from faster_whisper import WhisperModel

    name = FASTER_MODELS.get(model, model)
    device = os.environ.get("EDIT_ENGINE_WHISPER_DEVICE", "cpu").strip() or "cpu"
    if (name, device) not in _faster:
        _faster.clear()
        _faster[(name, device)] = WhisperModel(name, device=device, compute_type="int8" if device == "cpu" else "default",
                                               cpu_threads=max(1, (os.cpu_count() or 2) // 2))
    fw = _faster[(name, device)]
    log.info("transcribing %s (%.0f s) with faster-whisper %s on %s", path.name, len(audio) / WHISPER_SR, name, device)
    segments, info = fw.transcribe(
        np.ascontiguousarray(audio, dtype=np.float32),
        beam_size=1,
        word_timestamps=True,
        condition_on_previous_text=False,
        hallucination_silence_threshold=2.0,
        initial_prompt=prompt,
        language=language,
        vad_filter=False,
    )
    segs = [{"text": s.text, "start": s.start, "end": s.end, "avg_logprob": s.avg_logprob,
             "no_speech_prob": s.no_speech_prob,
             "words": [{"word": w.word, "start": w.start, "end": w.end, "probability": w.probability}
                       for w in (s.words or [])]} for s in segments]
    return {"language": info.language, "segments": segs}

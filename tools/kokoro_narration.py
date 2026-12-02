"""Read a story's narration aloud with Kokoro-82M (local, Apache-2.0) and measure when each on-screen line starts.

Input: a script JSON
    {"voice": "am_michael", "speed": 1.0,
     "sentences": [{"lines": [["on-screen text", "its spoken words"], ...], "pause": 0.4}, ...]}
Each sentence is spoken as one phrase (natural prosody); its lines are the narration lines it covers. Write numbers
and names the way they are said in the spoken half ("twenty two", "China" for Chyna). Kokoro's lexicon gets some
names wrong ("Celtics" is /kˈɛltɪks/): force the sound inline, "[Celtics](/sˈɛltɪks/)". Check names first with
`--check "text"`, which prints the phonemes.

Output: <out>.wav (24 kHz mono) and <out>.json {"duration", "lines": [{"text", "start"}]}: line starts come from
Kokoro's own word timestamps, so a story spec's `narration` durations and shot lengths follow the voice exactly
(`story` voiceover: {"path": "<out>.wav", "duck_db": -8}).

Kokoro needs torch and lives in its own venv (it is not a project dependency):
    python3.12 -m venv ~/.venvs/kokoro && ~/.venvs/kokoro/bin/pip install kokoro soundfile
    ~/.venvs/kokoro/bin/python -I tools/kokoro_narration.py script.json out
espeak-ng's bundled data path is broken on macOS (the library exit()s on load), so the espeak fallback for words
outside Kokoro's lexicon is off and an unknown word stops the run instead of being skipped silently: respell it.
"""

from __future__ import annotations

import json
import sys

import numpy as np
import soundfile as sf

import re

SR = 24000
PHONEME_RE = re.compile(r"\[([^\]]+)\]\(/[^)]*/\)")
LEAD_S = 0.15  # silence before the first word
TAIL_S = 0.25  # kept after a sentence's last audible sample, before its scripted pause


def _pipeline(voice: str):
    import misaki.espeak

    class _NoFallback:
        def __init__(self, *a, **k):
            raise RuntimeError("espeak fallback disabled")

    misaki.espeak.EspeakFallback = _NoFallback
    from kokoro import KPipeline

    return KPipeline(lang_code="b" if voice.startswith("b") else "a")


def _speak(pipe, text: str, voice: str, speed: float) -> tuple[np.ndarray, list[tuple[str, float]]]:
    """(audio, [(word, start s)]) of one sentence, words with letters/digits only."""
    wav, words, off = [], [], 0.0
    for r in pipe(text, voice=voice, speed=speed, split_pattern=None):
        a = r.audio.numpy() if hasattr(r.audio, "numpy") else np.asarray(r.audio)
        for tk in r.tokens or []:
            word = tk.text.strip()
            if not any(ch.isalnum() for ch in word):
                continue
            if not tk.phonemes:
                raise SystemExit(f"unknown word {word!r} in {text!r}: respell it in the spoken text")
            if tk.start_ts is not None:
                words.append((word, off + tk.start_ts))
        wav.append(a)
        off += len(a) / SR
    return np.concatenate(wav).astype(np.float32), words


def narrate(script: dict) -> tuple[np.ndarray, list[dict]]:
    voice, speed = script.get("voice", "am_michael"), float(script.get("speed", 1.0))
    pipe = _pipeline(voice)
    audio, lines, t = [np.zeros(int(LEAD_S * SR), np.float32)], [], LEAD_S
    for sent in script["sentences"]:
        pairs = sent["lines"]
        text = " ".join(sp for _, sp in pairs)
        wav, words = _speak(pipe, text, voice, speed)
        # trim the model's own silence so the pauses are the script's, but keep each sentence's last word whole:
        # a low threshold finds the true end of its decay and TAIL_S lets it settle (a tight trim clips it)
        loud = np.abs(wav) > 0.004
        i0 = max(0, int(np.argmax(loud)) - int(0.03 * SR))
        i1 = min(len(wav), len(wav) - int(np.argmax(loud[::-1])) + int(TAIL_S * SR))
        j = 0
        for screen, spoken in pairs:
            spoken = PHONEME_RE.sub(r"\1", spoken)  # [word](/phonemes/) is spoken as one word
            first = spoken.split()[0].strip(",.!?;:").lower()
            while j < len(words) and words[j][0].strip(",.!?;:").lower() != first:
                j += 1
            if j == len(words):
                raise SystemExit(f"line {screen!r}: word {first!r} not found in {[w for w, _ in words]}")
            lines.append({"text": screen, "start": round(t + max(0.0, words[j][1] - i0 / SR), 3)})
            j += len(spoken.split())  # a line's own words never start the next line
        audio.append(wav[i0:i1])
        t += (i1 - i0) / SR
        pause = float(sent.get("pause", 0.35))
        audio.append(np.zeros(int(pause * SR), np.float32))
        t += pause
    return np.concatenate(audio), lines


def check(text: str, voice: str = "am_michael") -> None:
    """Print the phonemes Kokoro will speak for `text` (names: verify before generating)."""
    pipe = _pipeline(voice)
    for r in pipe(text, voice=voice, split_pattern=None):
        print(r.phonemes)
        for tk in r.tokens or []:
            print(f"  {tk.text!r:>14} {tk.phonemes}")
        break


def main() -> None:
    if sys.argv[1] == "--check":
        check(" ".join(sys.argv[2:]))
        return
    script = json.load(open(sys.argv[1]))
    out = sys.argv[2]
    full, lines = narrate(script)
    sf.write(out + ".wav", full, SR)
    meta = {"voice": script.get("voice"), "speed": script.get("speed", 1.0),
            "duration": round(len(full) / SR, 3), "lines": lines}
    json.dump(meta, open(out + ".json", "w"), indent=1)
    print(f"{out}.wav: {meta['duration']:.2f}s, {len(lines)} lines")


if __name__ == "__main__":
    main()

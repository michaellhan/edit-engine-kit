"""Windows check: transcribe a speech sample with the engine's whisper path (faster-whisper here) and check the words."""

import sys
import time
from pathlib import Path

from edit_engine.transcribe import mlx_ok, transcribe

wav = Path(sys.argv[1])
assert not mlx_ok(), "this check is for machines without mlx"
t0 = time.time()
tr = transcribe(wav, cache_dir=Path("work/cache/transcripts"))
print(f"{time.time() - t0:.1f} s, language {tr.language!r}: {tr.text}")
for w in tr.words:
    print(f"  {w.start:6.2f}-{w.end:6.2f} {w.text}")
text = tr.text.lower()
assert "fox" in text and "lazy dog" in text, text
starts = [w.start for w in tr.words]
assert starts == sorted(starts) and tr.words[-1].end > 3.0, starts
cached = transcribe(wav, cache_dir=Path("work/cache/transcripts"))
assert cached.text == tr.text
print("whisper ok")

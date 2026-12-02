"""Music from a reference edit: find the song, fetch the full track, verify it, and write the edit's version.

Reference edits usually ride a recognisable song, but TikTok tags it "original sound" and the clip's audio is
not reusable as is: under an interview intro the music is buried in the dialogue, and the clip is only the
few seconds the editor used. `take()`:

1. downloads the reference (yt-dlp; or takes a local file) and transcribes it (whisper, cached);
2. finds where the music is: `music_section()` measures the biggest low-band rise (the drop) and tells a
   dialogue intro (speech, then the drop, then music: "interview -> montage") from a song with lyrics;
3. names the song: Gemini listens to the clean music section (title, artist, lyrics heard), plus the
   whisper lyrics; those become search queries (SoundCloud first, then YouTube);
4. downloads candidates and verifies each against the clip by chroma cross-correlation over playback rates
   (`chroma_match`, pitch-roll aware, so sped-up / nightcore / slowed versions match): the right song scores
   ~0.98, other songs <= 0.6, accept >= MATCH_MIN. Nothing the model says is trusted until the audio matches;
5. writes `<project>/music/ref_<name>.wav`: the full track at the edit's speed (and pitch), plus a sidecar
   `ref_<name>.json` with the match and the reference's marks (where its drop is in that file). Without a
   verified track it writes the clip's clean music section instead (drop at 0 for a dialogue intro).

`create` reads the sidecar (`apply_marks`): bars are phased so a bar starts on the reference's drop, and
`create --intro <clip>` opens every design with the user's own clip and lands the drop on the frame after it.
"""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

SR = 22050
HOP = 512
MATCH_MIN = 0.8  # chroma similarity: right song 0.98-0.997 on the user's refs, wrong songs 0.32-0.59
RATES = (0.6, 1.7)  # playback rates scanned (slowed ... sped up)
DROP_RATIO = 1.8  # low-band energy after / before for a drop
LOW_HZ = 150.0
SEARCH_ENGINES = ("scsearch", "ytsearch")  # SoundCloud needs no login; YouTube often asks to confirm "not a bot"
REMIX_WORDS = ("slowed", "sped", "reverb", "nightcore", "cover", "8d", "loop", "hour", "instrumental", "karaoke",
               "remix", "edit audio", "bass boosted")


# --- audio helpers ----------------------------------------------------------------------------------------

def decode(path: Path | str, *, start: float = 0.0, duration: float | None = None, sr: int = SR) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{start:.3f}"] if start > 0 else []) + ["-i", str(path)]
    cmd += (["-t", f"{duration:.3f}"] if duration else []) + ["-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.float32).copy()


def low_band(y: np.ndarray, sr: int = SR, hop: int = HOP) -> np.ndarray:
    """Energy below LOW_HZ per hop: kicks and bass, which speech barely has."""
    import librosa

    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    f = librosa.fft_frequencies(sr=sr, n_fft=2048)
    return S[f < LOW_HZ].sum(0)


# --- where the music is ----------------------------------------------------------------------------------

@dataclass
class Section:
    kind: str  # "dialogue_intro" (speech, then the drop, then music) | "music" (the whole clip is the song)
    start: float  # where the clean music starts in the clip (seconds)
    drop: float | None  # the reference's drop in the clip, if it has one
    duration: float
    speech_end: float | None = None


def find_drop(low: np.ndarray, hop_s: float, *, before_s: float = 1.5, after_s: float = 2.0,
              ratio: float = DROP_RATIO) -> float | None:
    """The time of the biggest rise in low-band energy (mean over `after_s` vs mean over `before_s`), when the
    rise is at least `ratio`."""
    n = len(low)
    b, a = max(1, round(before_s / hop_s)), max(1, round(after_s / hop_s))
    if n < b + a + 1:
        return None
    cs = np.concatenate([[0.0], np.cumsum(low)])
    i = np.arange(b, n - a)
    pre = (cs[i] - cs[i - b]) / b
    post = (cs[i + a] - cs[i]) / a
    r = post / (pre + 1e-6 * (post.max() + 1e-9))
    k = int(np.argmax(r))
    if r[k] < ratio:
        return None
    # the rise's first frame: walk back while energy is already above the midpoint
    j = int(i[k])
    mid = (pre[k] + post[k]) / 2
    while j + 1 < n and low[j] < mid and j < i[k] + a:
        j += 1
    while j > i[k] - b and low[j - 1] >= mid:
        j -= 1
    return round(j * hop_s, 3)


def music_section(words: list[tuple[float, float]], low: np.ndarray, hop_s: float, duration: float) -> Section:
    """Where the reusable music is. A dialogue intro talks fast before the drop and (almost) not after it;
    sung lyrics run on both sides."""
    drop = find_drop(low, hop_s)
    if drop is None or not words:
        return Section("music", 0.0, drop, duration)
    before = [w for w in words if (w[0] + w[1]) / 2 < drop]
    after = [w for w in words if (w[0] + w[1]) / 2 >= drop]
    wps_before = len(before) / max(drop, 1e-3)
    wps_after = len(after) / max(duration - drop, 1e-3)
    if len(before) >= 3 and drop >= 2.0 and duration - drop >= 2.0 and wps_after < 0.35 * wps_before:
        return Section("dialogue_intro", drop, drop, duration, speech_end=max(w[1] for w in before))
    return Section("music", 0.0, drop, duration)


# --- verification ---------------------------------------------------------------------------------------

@dataclass
class Match:
    score: float  # mean chroma cosine at the best alignment, ~1 = same recording
    rate: float  # clip plays the song at this rate (1.25 = sped up 25%)
    shift: int  # chroma roll in semitones at the match (= 12 log2 rate for a resampled "nightcore" version)
    offset: float  # song seconds where the clip's section starts
    z: float = 0.0  # peak height over the other offsets, in standard deviations

    @property
    def mode(self) -> str:
        if abs(self.rate - 1) < 0.015:
            return "same"
        return "resample" if self.shift == round(12 * math.log2(self.rate)) and self.shift != 0 else "tempo"


def chroma(y: np.ndarray, sr: int = SR, hop: int = HOP) -> np.ndarray:
    import librosa

    c = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop)
    c = c - c.mean(0, keepdims=True)
    return c / (np.linalg.norm(c, axis=0, keepdims=True) + 1e-9)


def _scan(cc: np.ndarray, cs: np.ndarray, rates, shifts_for) -> tuple[float, float, int, int, float]:
    n = cs.shape[1]
    best = (-1.0, 1.0, 0, 0, 0.0)
    for r in rates:
        m = int(round(cc.shape[1] * r))
        if m < 8 or m >= n:
            continue
        idx = np.minimum(np.round(np.arange(m) / r).astype(int), cc.shape[1] - 1)
        x = cc[:, idx]
        size = 1 << int(math.ceil(math.log2(n + m)))
        fs = np.fft.rfft(cs, size, axis=1)
        for sh in shifts_for(r):
            xs = np.roll(x, -sh, axis=0)
            tot = np.fft.irfft((fs * np.conj(np.fft.rfft(xs, size, axis=1))).sum(0), size)[: n - m + 1] / m
            k = int(np.argmax(tot))
            if tot[k] > best[0]:
                z = float((tot[k] - np.median(tot)) / (tot.std() + 1e-9))
                best = (float(tot[k]), float(r), int(sh), k, z)
    return best


def chroma_match(clip: np.ndarray, song: np.ndarray, sr: int = SR, hop: int = HOP) -> Match:
    """Best alignment of the clip inside the song over playback rates RATES (clip time t <-> song time
    offset + rate * t), trying both the unshifted chroma (time-stretched, pitch kept) and the chroma rolled by
    the rate's semitones (resampled: faster = higher)."""
    cc, cs = chroma(clip, sr, hop), chroma(song, sr, hop)

    def shifts(r: float) -> set[int]:
        return {0, round(12 * math.log2(r))}

    coarse = _scan(cc, cs, np.arange(RATES[0], RATES[1] + 1e-9, 0.01), shifts)
    r0 = coarse[1]
    fine = _scan(cc, cs, np.arange(r0 - 0.01, r0 + 0.0101, 0.002), lambda r: {coarse[2]})
    s, r, sh, k, z = max(coarse, fine, key=lambda b: b[0])
    return Match(score=round(s, 4), rate=round(r, 3), shift=sh, offset=round(k * hop / sr, 3), z=round(z, 1))


# --- identification + search ----------------------------------------------------------------------------

@dataclass
class SongGuess:
    title: str = ""
    artist: str = ""
    confidence: float = 0.0
    lyrics: str = ""
    by: str = ""


def gemini_guess(client, audio: Path) -> SongGuess | None:
    from pydantic import BaseModel

    from .ai.gemini import GeminiUnavailable, Image

    class Guess(BaseModel):
        title: str
        artist: str
        confidence: float
        version_notes: str
        lyrics_heard: str

    if client is None or not client.available:
        return None
    try:
        g = client.generate(
            "director", "Identify this song. It is the audio of a TikTok edit; it may be sped up, slowed, pitched "
            "or remixed. Give the ORIGINAL song's title and artist ('Unknown' if you do not know it; do not guess "
            "a famous song that merely sounds similar), your confidence 0-1, notes on this version (speed, remix, "
            "which part of the song), and every lyric you hear, verbatim.", Guess,
            images=[Image(data=audio.read_bytes(), mime="audio/mpeg")], temperature=0.1)
    except GeminiUnavailable as exc:
        log.warning("song identification failed: %s", exc)
        return None
    unknown = g.title.strip().lower() in ("", "unknown")
    return SongGuess(title="" if unknown else g.title, artist="" if unknown else g.artist,
                     confidence=0.0 if unknown else g.confidence, lyrics=g.lyrics_heard, by="gemini")


def lyric_queries(text: str, n_words: int = 5, n: int = 3) -> list[str]:
    """Search queries from sung lyrics: short runs of words from the start, middle and end. Lyric search on
    SoundCloud matches uploads whose description quotes the lyrics, and only short exact runs hit."""
    words = re.findall(r"[A-Za-z']+", text)
    if len(words) < n_words:
        return []
    starts = sorted({round(i * (len(words) - n_words) / max(1, n - 1)) for i in range(n)})
    return [" ".join(words[s:s + n_words]) for s in starts]


MAX_QUERIES = 8


def search_queries(guess: SongGuess | None, whisper_lyrics: str, song: str = "") -> list[str]:
    qs = []
    if song:
        qs.append(song)
    if guess and guess.title and guess.confidence >= 0.4:
        qs.append(f"{guess.artist} {guess.title}".strip())
    a = lyric_queries(whisper_lyrics)
    b = lyric_queries(guess.lyrics) if guess else []
    for i in range(max(len(a), len(b))):  # interleave: the two transcriptions err in different words
        qs += [x[i] for x in (a, b) if i < len(x)]
    out: list[str] = []
    for q in qs:
        if q.lower() not in (x.lower() for x in out):
            out.append(q)
    return out[:MAX_QUERIES]


def remix_penalty(title: str) -> int:
    t = title.lower()
    return sum(w in t for w in REMIX_WORDS)


STOP = {"the", "and", "feat", "official", "video", "audio", "lyrics", "lyric", "music", "with", "from", "version",
        "full", "song", "edit", "prod", "ver"}


def core_title(title: str) -> str:
    """An upload title without brackets and remix words: 'dying slowly – g0r3 (Slowed ☆ Edited)' -> 'dying
    slowly – g0r3'."""
    t = re.sub(r"[(\[{].*?[)\]}]", " ", title)
    t = re.sub(r"\b(" + "|".join(re.escape(w) for w in REMIX_WORDS + ("up", "edited", "version")) + r")\b", " ", t,
               flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -–|/:")


def _tokens(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9']{3,}", text.lower()))
    return {w for w in words if w not in STOP and not any(w.startswith(r.split()[0]) for r in REMIX_WORDS)}


def title_echo(title: str, query: str) -> bool:
    """The hit's title repeats the query's words: it matched on its title (a song that merely contains those
    words), not on lyrics quoted in its description, which is what a lyric search is for."""
    q = {w[:4] for w in re.findall(r"[a-z']{3,}", query.lower())}
    return len({w[:4] for w in re.findall(r"[a-z']{3,}", title.lower())} & q) >= 2


def song_clusters(hits: list[dict]) -> list[list[dict]]:
    """Group lyric-search hits that name the same song (>= 2 title words in common, ignoring the query's own
    words), biggest group first. Uploads of the right song tend to come back several times: re-uploads,
    sped-up and slowed versions, from different lyric snippets."""
    clusters: list[tuple[set[str], list[dict]]] = []
    for h in hits:
        tok = _tokens(h["title"]) - _tokens(h["query"])
        for ctok, members in clusters:
            if len(tok & ctok) >= 2:
                members.append(h)
                ctok |= tok
                break
        else:
            clusters.append((set(tok), [h]))

    def weight(c: list[dict]) -> tuple:
        real = [h for h in c if not title_echo(h["title"], h["query"])]
        w = len(real) + 0.3 * (len(c) - len(real)) + 2 * len({h["query"] for h in real})
        return (-w, min(remix_penalty(h["title"]) for h in c))

    return [sorted(m, key=lambda h: remix_penalty(h["title"])) for _, m in sorted(clusters, key=lambda c: weight(c[1]))]


def candidate_order(hits: list[dict], named: list[str], title_search) -> list[dict]:
    """Downloads to try, in order: hits for a named song (user/Gemini), then each lyric cluster, biggest
    first, led by a search for its clean title (finds the original upload when the lyric hits are sped-up or
    slowed re-uploads). `title_search(query) -> hits`."""
    out = [h for h in hits if h["query"] in named]
    for c in song_clusters([h for h in hits if h["query"] not in named]):
        if len(c) >= 2:
            q = core_title(c[0]["title"])
            extra = [{**h, "query": q} for h in title_search(q)] if q else []
            out += sorted(extra, key=lambda h: remix_penalty(h["title"]))[:2]
        out += c
    return out


def search(query: str, *, engine: str, n: int = 4) -> list[dict]:
    """[{url, title, duration}] from yt-dlp's search (flat, no download)."""
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        return []
    try:
        out = subprocess.run([ytdlp, "--no-warnings", "--flat-playlist", "--print",
                              "%(webpage_url)s\t%(title)s\t%(duration)s\t%(uploader)s", f"{engine}{n}:{query}"],
                             capture_output=True, text=True, timeout=90).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("search %s failed: %s", engine, exc)
        return []
    res = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 4 or not parts[0].startswith("http"):
            continue
        try:
            dur = float(parts[2])
        except ValueError:
            dur = 0.0
        if 30 <= dur <= 900:
            res.append({"url": parts[0], "title": parts[1], "duration": dur,
                        "uploader": "" if parts[3] == "NA" else parts[3]})
    return res


def fetch_audio(url: str, dest: Path) -> Path | None:
    """Best audio of `url` into `dest` (cached by URL)."""
    dest.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"\W+", "_", url.split("://", 1)[-1])[-80:]
    have = [p for p in dest.glob(f"{slug}.*") if p.suffix != ".part"]
    if have:
        return have[0]
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        return None
    try:
        subprocess.run([ytdlp, "-q", "--no-warnings", "--no-playlist", "-f", "ba/b", "-o", str(dest / f"{slug}.%(ext)s"),
                        "--", url], check=True, capture_output=True, timeout=300)
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("could not download %s: %s", url, getattr(exc, "stderr", b"")[-300:] or exc)
        return None
    have = [p for p in dest.glob(f"{slug}.*") if p.suffix != ".part"]
    return have[0] if have else None


# --- output ---------------------------------------------------------------------------------------------

def write_version(src: Path, out: Path, m: Match) -> None:
    """The full track as the edit plays it: same speed, and same pitch when the edit resampled it."""
    if m.mode == "same":
        af = "aresample=44100"
    elif m.mode == "resample":
        af = f"aresample=44100,asetrate={44100 * m.rate:.1f},aresample=44100"
    else:
        af = f"atempo={m.rate:.4f}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-af", af, "-ac", "2", "-ar", "44100",
                    str(out)], check=True)


def marks_for(sec: Section, m: Match | None) -> dict:
    """Reference marks in the written file's seconds."""
    if m is None:  # the file is the clip from sec.start
        return {"drop_s": round((sec.drop - sec.start), 3) if sec.drop is not None else None,
                "ref_start_s": 0.0, "ref_end_s": round(sec.duration - sec.start, 3)}
    base = m.offset / (m.rate if m.mode != "same" else 1.0)  # file seconds of the clip's section start

    def at(t: float) -> float:
        return round(base + (t - sec.start), 3)

    return {"drop_s": at(sec.drop) if sec.drop is not None else None, "ref_start_s": at(0.0),
            "ref_end_s": at(sec.duration)}


@dataclass
class RefMusic:
    name: str
    source: str  # the reference (URL or file)
    clip: str  # local reference video
    section: dict
    out: str = ""
    sidecar: str = ""
    verified: bool = False
    song: dict = field(default_factory=dict)  # title, artist, url, by
    match: dict = field(default_factory=dict)
    marks: dict = field(default_factory=dict)
    tried: list[dict] = field(default_factory=list)


def music_name(name: str | None, song: dict, clip: Path) -> str:
    """`name`, else the verified song's title, else the reference's creator + id, else the file stem."""
    if not name and song.get("title"):
        name = song["title"]
    if not name:
        info = clip.with_suffix(".info.json")
        try:
            d = json.loads(info.read_text()) if info.exists() else {}
        except (OSError, json.JSONDecodeError):
            d = {}
        if d.get("uploader"):
            name = f"{d['uploader']}_{str(d.get('id', ''))[-6:]}"
    return re.sub(r"\W+", "_", (name or clip.stem).lower()).strip("_")[:40] or "music"


def _resolve(src: str) -> Path:
    if re.match(r"https?://", src):
        from .userrefs import download, refs_root

        p = download(src, refs_root() / "user")
        if p is None:
            raise RuntimeError(f"could not download {src}")
        return p
    p = Path(src)
    if not p.exists():
        raise FileNotFoundError(src)
    return p


def take(src: str, project: Path, *, name: str | None = None, client=None, song: str = "",
         song_url: str = "", max_downloads: int = 6, cache: Path | None = None) -> RefMusic:
    """Find, verify and write the music of reference `src` into `<project>/music/ref_<name>.wav`."""
    from .config import get_settings
    from .transcribe import transcribe

    cache = cache or get_settings().work_dir / "cache"
    work = cache / "refmusic"
    work.mkdir(parents=True, exist_ok=True)
    clip = _resolve(src)
    y = decode(clip)
    duration = len(y) / SR
    tr = transcribe(clip, cache_dir=cache / "transcripts")
    words = [(w.start, w.end) for w in tr.words if w.text.strip()]
    sec = music_section(words, low_band(y), HOP / SR, duration)
    lyrics = " ".join(w.text for w in tr.words if (w.start + w.end) / 2 >= sec.start)
    res = RefMusic(name="", source=src, clip=str(clip), section=asdict(sec))
    log.info("%s: %s, music from %.2fs, drop %s", clip.name, sec.kind, sec.start, sec.drop)

    part = y[int(sec.start * SR):]
    mp3 = work / f"{re.sub(r'\W+', '_', clip.stem)[-60:]}_section.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{sec.start:.3f}", "-i", str(clip), "-vn", "-ac", "1",
                    "-b:a", "128k", str(mp3)], check=True)
    guess = gemini_guess(client, mp3)
    if guess:
        res.song = {"title": guess.title, "artist": guess.artist, "confidence": guess.confidence, "by": guess.by}

    cands: list[dict] = [{"url": song_url, "title": "(given)", "query": "--song-url"}] if song_url else []
    named = [q for q in (song, f"{guess.artist} {guess.title}".strip() if guess and guess.title
                         and guess.confidence >= 0.4 else "") if q]
    hits = []
    for q in search_queries(guess, lyrics, song):
        for eng in SEARCH_ENGINES:
            hits += [{**h, "query": q} for h in search(q, engine=eng)]
    cands += candidate_order(hits, named, lambda q: search(q, engine=SEARCH_ENGINES[0]))
    seen: set[str] = set()
    best: tuple[Match, dict, Path] | None = None
    downloads = 0
    for c in cands:
        if c["url"] in seen or downloads >= max_downloads or len(seen) >= 3 * max_downloads:
            continue
        seen.add(c["url"])
        path = fetch_audio(c["url"], work / "dl")
        if path is None:  # e.g. YouTube's "confirm you're not a bot": doesn't use the budget
            res.tried.append({**c, "error": "download failed"})
            continue
        downloads += 1
        m = chroma_match(part, decode(path))
        res.tried.append({**c, "score": m.score, "rate": m.rate})
        log.info("  %.3f @%.3fx  %s", m.score, m.rate, c["title"])
        if best is None or m.score > best[0].score:
            best = (m, c, path)
        if m.score >= MATCH_MIN:
            break

    verified = best is not None and best[0].score >= MATCH_MIN
    if verified and not res.song.get("title"):  # named by the lyric search: the verified upload's clean title
        res.song.update({"title": core_title(best[1]["title"]), "artist": best[1].get("uploader", ""),
                         "by": "lyrics search + audio match"})
    name = music_name(name, res.song if verified else {}, clip)
    res.name = name
    music_dir = project / "music"
    music_dir.mkdir(parents=True, exist_ok=True)
    out = music_dir / f"ref_{name}.wav"
    if verified:
        m, c, path = best
        write_version(path, out, m)
        res.verified = True
        res.match = {**asdict(m), "mode": m.mode}
        res.song.update({"url": c["url"], "upload_title": c["title"]})
        res.marks = marks_for(sec, m)
    else:  # the clip's own clean music
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{sec.start:.3f}", "-i", str(clip), "-vn", "-ac", "2",
                        "-ar", "44100", str(out)], check=True)
        res.marks = marks_for(sec, None)
    res.out = str(out)
    side = out.with_suffix(".json")
    res.sidecar = str(side)
    side.write_text(json.dumps({"ref_music": asdict(res)}, indent=1))
    _note_source(project, res)
    return res


def _note_source(project: Path, r: RefMusic) -> None:
    f = project / "SOURCES.md"
    song = f"\"{r.song.get('title')}\" by {r.song.get('artist')}" if r.song.get("title") else "unidentified song"
    how = (f"full track {r.song.get('url')} verified {r.match['score']:.2f} at {r.match['rate']:.2f}x"
           if r.verified else "the reference clip's own music section (no verified full track)")
    line = f"- music/{Path(r.out).name}: {song}, from reference {r.source}; {how}\n"
    text = f.read_text() if f.exists() else "# Sources\n"
    lines = [ln for ln in text.splitlines(keepends=True) if not ln.startswith(f"- music/{Path(r.out).name}:")]
    if not any("## Music from reference edits" in ln for ln in lines):
        lines.append("\n## Music from reference edits\n")
    f.write_text("".join(lines) + line)


# --- use in create --------------------------------------------------------------------------------------

def load_marks(music_file: Path) -> dict | None:
    side = Path(music_file).with_suffix(".json")
    if not side.exists():
        return None
    try:
        return json.loads(side.read_text()).get("ref_music")
    except (OSError, json.JSONDecodeError):
        return None


def apply_marks(a, drop_s: float | None) -> int | None:
    """Phase the bar grid so a bar starts on the beat nearest the reference's drop (the reference shows where
    the downbeat is better than the bar-phase heuristic), and mark it as a drop. Returns the drop's bar."""
    if drop_s is None or not a.beats:
        return None
    beats = list(a.beats)
    k = int(np.argmin([abs(b - drop_s) for b in beats]))
    a.downbeats = beats[k % 4::4]
    bar = (k - k % 4) // 4
    st = dict(a.structure or {})
    drops = list(st.get("drops", []))
    beat_s = 60.0 / a.tempo if a.tempo > 0 else 0.5
    if not any(abs(d - beats[k]) < 2 * beat_s for d in drops):
        drops = sorted(drops + [beats[k]])
    st["drops"] = drops
    a.structure = st
    return bar

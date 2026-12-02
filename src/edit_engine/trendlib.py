"""Trending TikTok sounds into the music library: download, measure, tag, catalogue.

The user, 2026-12-02: "stick to trending tiktok audios". `trending.py` measures which sounds edit accounts post with;
this module gets the top ones onto disk and into `music_catalog.json`, so `musiccatalog suggest` (which only offers
trending / liked sounds) has real choices:

    python -m edit_engine.trendlib fetch [-n 100] [--dry-run]   # download the top sounds not in the catalog yet
    python -m edit_engine.trendlib tag [--no-gemini] [--analyze]  # drops (loudness), Gemini listens once, catalogue

fetch: SoundCloud first, then YouTube (Chrome cookies for the bot check). A hit must carry the sound's core title and
one of its authors, last 60-420 s, and not be a 30 s preview; the slowed / sped version is preferred when that is the
version edit accounts post. Files land in assets/music-library/music/<stem>.m4a with <stem>.src.txt (id | title |
uploader | duration | via ...) and <stem>.info.json (the source, so a re-download is exact).

tag: the engine's beat analysis (cached) + musictaste's drop finder give bpm, the drops and how long the intro stays
quiet; Gemini (flash, one call per song on 45 s around the drop, cached) gives lane, moods, energy, vocals and the edit
types it fits. Songs Gemini hears as something else entirely are left out (the download was the wrong song). Seasonal
songs (Christmas) and hard-no genres never go in.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from . import musiccatalog, trending
from .config import REPO_ROOT

LIB = REPO_ROOT / "assets" / "music-library" / "music"
CACHE = REPO_ROOT / "work" / "cache"
MIN_S, MAX_S = 60.0, 420.0
SKIP_TITLE = re.compile(r"christmas|xmas|navidad|jingle|santa\b", re.I)
_PROMO = re.compile(r"\b(out (?:now|\w+ \d+)|unreleased|prod\.? .*|official .*|lyrics?|video|audio|4k|hd)\b", re.I)


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", s.lower())).strip("_")


def stem_for(title: str, artist: str, variant: str | None) -> str:
    base, _ = trending.split_variant(title)
    base = _PROMO.sub("", base).strip(" -")
    first = re.split(r"\s*(?:,|&|\bx\b|feat\.?|ft\.?)\s*", artist or "", maxsplit=1)[0]
    parts = [slug(base)] + ([slug(variant)] if variant and slug(variant) not in slug(base) else []) + [slug(first)]
    return "_".join(p for p in parts if p)[:70]


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", trending.fold(s)) if len(t) > 1 or t.isdigit()}


def in_catalog(sound: dict, catalog: list[dict]) -> bool:
    for s in catalog:
        r = trending.trending_rank(s.get("title", ""), s.get("artist"), sounds=(sound,))
        if r is not None:
            return True
    return False


def candidates(n: int) -> list[dict]:
    """The top-n trending sounds worth fetching: named, not seasonal, not in the catalog or already on disk."""
    catalog = musiccatalog.songs()
    out = []
    for snd in trending.trending_sounds()[:n]:
        title, artist = snd.get("title") or "", snd.get("artist") or ""
        if trending.is_original(title) or not title or SKIP_TITLE.search(title):
            continue
        if in_catalog(snd, catalog):
            continue
        stem = stem_for(title, artist, snd.get("variant"))
        if any(LIB.glob(f"{stem}.*")):
            continue
        out.append({**snd, "stem": stem})
    return out


def _search(query: str, engine: str, n: int = 6) -> list[dict]:
    from .refmusic import search
    return search(query, engine=engine, n=n)


def pick_hit(snd: dict, hits: list[dict]) -> dict | None:
    """The hit that is this sound: core title words all present, an author named, plausible length; prefer the
    variant edit accounts post (slowed / sped) and penalise other variants."""
    base, _ = trending.split_variant(snd["title"])
    want = _tokens(_PROMO.sub("", base)) or _tokens(base)
    authors = [a for a in trending.artist_norms(snd.get("artist")) if len(a) > 2]
    variant = (snd.get("variant") or "").lower()
    best, best_score = None, -1e9
    for h in hits:
        if not (MIN_S <= h["duration"] <= MAX_S):
            continue
        words = _tokens(h["title"])
        if not want <= words:
            continue
        where = trending._alnum(f"{h['title']} {h.get('uploader', '')}").replace(" ", "")
        if authors and not any(a in where for a in authors):
            continue
        score = 1.0 if any(a in trending._alnum(h.get("uploader", "")).replace(" ", "") for a in authors) else 0.0
        ht = h["title"].lower()
        for v in ("slowed", "sped", "speed", "nightcore", "remix", "reverb"):
            if v in ht:
                score += 3 if v in variant else -2
        if variant and any(v in variant for v in ("slowed", "sped")) and not any(v in ht for v in ("slowed", "sped")):
            score -= 1
        score -= 0.01 * len(words - want)
        if score > best_score:
            best, best_score = h, score
    return best


def download(url: str, stem: str) -> Path | None:
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        return None
    LIB.mkdir(parents=True, exist_ok=True)
    cmd = [ytdlp, "-q", "--no-warnings", "--no-playlist", "-f", "ba[ext=m4a]/ba", "-x", "--audio-format", "m4a",
           "--write-info-json", "-o", str(LIB / f"{stem}.%(ext)s")]
    if "youtube" in url or "youtu.be" in url:
        cmd += ["--cookies-from-browser", "chrome"]
    try:
        subprocess.run(cmd + ["--", url], check=True, capture_output=True, timeout=400)
    except (subprocess.SubprocessError, OSError) as e:
        print(f"  download failed: {getattr(e, 'stderr', b'')[-200:] or e}", flush=True)
        return None
    p = LIB / f"{stem}.m4a"
    return p if p.exists() else None


def _duration(p: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                             capture_output=True, text=True, timeout=60).stdout
        return float(out.strip() or 0)
    except (subprocess.SubprocessError, OSError, ValueError):
        return 0.0


def fetch(n: int = 100, dry_run: bool = False) -> list[str]:
    got = []
    for snd in candidates(n):
        artist = snd.get("artist") or ""
        base, _ = trending.split_variant(snd["title"])
        variant = snd.get("variant") or ""
        q = " ".join(x for x in (_PROMO.sub("", base).strip(), variant if "slow" in variant or "sped" in variant
                                 else "", artist) if x)
        hit = None
        for engine in ("scsearch", "ytsearch"):
            hit = pick_hit(snd, _search(q, engine))
            if hit is None and variant:
                hit = pick_hit({**snd, "variant": ""}, _search(f"{_PROMO.sub('', base).strip()} {artist}", engine))
            if hit is None:
                continue
            print(f"#{snd['rank']:3d} {snd['title']} - {artist} -> {hit['title']} ({hit['duration']:.0f} s, "
                  f"{engine[:2]})", flush=True)
            if dry_run:
                break
            p = download(hit["url"], snd["stem"])
            if p is None or _duration(p) < 0.9 * hit["duration"] or _duration(p) < MIN_S:
                if p is not None:  # a 30 s preview (SoundCloud Go tracks): try the next engine
                    print(f"  preview only ({_duration(p):.0f} s); next source", flush=True)
                    p.unlink(missing_ok=True)
                    (LIB / f"{snd['stem']}.info.json").unlink(missing_ok=True)
                hit = None
                continue
            vid = hit["url"].rstrip("/").split("=")[-1].split("/")[-1]
            (LIB / f"{snd['stem']}.src.txt").write_text(
                f"{vid} | {hit['title']} | {hit.get('uploader') or artist} | {hit['duration']:.0f} | via "
                f"{'soundcloud' if engine == 'scsearch' else 'youtube'} (trending TikTok sound #{snd['rank']}: "
                f"{snd['title']} - {artist})\n")
            (LIB / f"{snd['stem']}.trend.json").write_text(json.dumps(
                {k: snd.get(k) for k in ("rank", "title", "artist", "variant", "accounts", "videos", "median_views",
                                         "niches", "last_seen", "samples")}, ensure_ascii=False, indent=1))
            got.append(snd["stem"])
            break
        if hit is None:
            print(f"#{snd['rank']:3d} {snd['title']} - {artist}: no matching full song found", flush=True)
    return got


# ---------- tag ----------
def quiet_intro(p: Path) -> float:
    """Seconds until the music first reaches its loud level (within 6 dB of the 90th percentile)."""
    import numpy as np

    from .musictaste import HOP, loudness
    db, _ = loudness(p)
    loud = float(np.percentile(db, 90)) - 6.0
    idx = int(np.argmax(np.asarray(db) >= loud))
    return round(idx * HOP, 2)


def listen(client, p: Path, at: float, snd: dict) -> dict | None:
    """Gemini's tags for 45 s of the song from 10 s before `at`."""
    from pydantic import BaseModel

    from .ai.gemini import GeminiUnavailable, Image

    data = json.loads(musiccatalog.CATALOG.read_text())
    lanes = "\n".join(f"- {k}: {v}" for k, v in data["lanes"].items() if k not in data.get("hard_no_lanes", {}))
    moods = sorted({m for s in data["songs"] for m in s.get("moods", [])})

    class Tags(BaseModel):
        same_song: bool
        lane: str
        moods: list[str]
        energy: int
        vocals: str
        fits: list[str]
        sound: str

    with tempfile.TemporaryDirectory() as td:
        mp3 = Path(td) / "clip.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, at - 10):.2f}", "-t", "45", "-i", str(p),
                        "-ac", "1", "-b:a", "64k", str(mp3)], check=True)
        prompt = (
            f"This audio should be '{snd['title']}' by {snd.get('artist') or 'unknown'}, a sound TikTok edit accounts "
            f"are posting with now (heard on {', '.join(snd.get('niches') or {}) or 'edits'}). Listen and tag it for "
            "a music catalogue used to pair songs with short video edits.\n"
            "same_song: false only if this is clearly not that song (e.g. a talk, a different genre than the title "
            "implies, a reaction video); true otherwise.\n"
            f"lane: exactly one of these keys:\n{lanes}\n"
            f"moods: 2-4 from this vocabulary when they fit (else your own single words): {', '.join(moods)}\n"
            "energy: 1 (calm) to 5 (relentless).\n"
            "vocals: the main voice, one of rap, sung, chant (chopped vocal loops and shouted hooks count as chant), "
            "vocoder, none (instrumental).\n"
            "fits: 2-4 edit types this suits, from: rage, hype, aura, sad, nostalgic, epic, ironic, glamour, triumph, "
            "storyline, dance, speed, eerie.\n"
            "sound: one short line on what is heard (instruments, tempo feel, the vocal), no praise.")
        try:
            t = client.generate("analysis", prompt, Tags, images=[Image(data=mp3.read_bytes(), mime="audio/mpeg")],
                                temperature=0.2)
        except GeminiUnavailable as e:
            print(f"  gemini: {e}", flush=True)
            return None
    out = t.model_dump()
    if out["lane"] not in data["lanes"] or out["lane"] in data.get("hard_no_lanes", {}):
        out["lane"] = ""
    out["fits"] = [f for f in out["fits"] if f in data["edit_types"]][:4]
    out["energy"] = max(1, min(5, int(out["energy"])))
    v = out["vocals"].strip().lower()
    out["vocals"] = v if v in musiccatalog.VOCALS else (
        "chant" if "chop" in v or "chant" in v or "shout" in v else "none" if "instrument" in v or not v else
        "sung" if "sing" in v or "sung" in v else "rap")
    return out


def _guess_lane(title: str, artist: str, niches: dict) -> str:
    t = f"{title} {artist}".lower()
    if re.search(r"montagem|funk|brega|automotivo|batalla|mtg\b", t):
        return "funk"
    if re.search(r"slowed|phonk|core\b|void|drift", t) or (title.isupper() and len(title.split()) <= 3):
        return "phonk"
    if set(niches) & {"nba", "nfl"}:
        return "us_rap"
    return "phonk"


def tag(use_gemini: bool = True, only: list[str] | None = None, analyze: bool = False) -> list[str]:
    """Catalogue every fetched sound not in the catalog yet. Drops come from the loudness pass (a cheap 8 kHz
    decode); `analyze` also runs the engine's beat analysis for the bpm (CPU-heavy: run it under heavy). Jobs analyse
    their song themselves either way."""
    from .musictaste import song_info
    from .pipeline import analyze_music

    data = json.loads(musiccatalog.CATALOG.read_text())
    have = {s["stem"] for s in data["songs"]}
    client = None
    if use_gemini:
        from .ai.gemini import make_client
        client = make_client(max_calls=200)
        if not client.available or client.blocked():
            print(f"(no Gemini: {client.blocked() or 'no key'}; tags guessed from the genre)", flush=True)
            client = None
    todo = []
    for side in sorted(LIB.glob("*.trend.json")):
        stem = side.name[: -len(".trend.json")]
        if stem not in have and (not only or stem in only) and (LIB / f"{stem}.m4a").exists():
            todo.append(stem)

    def prepare(stem: str) -> dict | None:
        """Measure and listen (Gemini calls are network-bound, so four run at once)."""
        p = LIB / f"{stem}.m4a"
        snd = json.loads((LIB / f"{stem}.trend.json").read_text())
        try:
            if analyze:
                analyze_music(p, CACHE)
            info = song_info(p, CACHE)
        except Exception as e:  # noqa: BLE001 - one bad file never stops the batch
            print(f"{stem}: analysis failed ({e})", flush=True)
            return None
        drop, intro = info["drops"][0], quiet_intro(p)
        tags = listen(client, p, drop, snd) if client else None
        if tags and not tags["same_song"]:
            print(f"{stem}: Gemini hears another song ({tags['sound']}); left out", flush=True)
            return None
        base, _ = trending.split_variant(snd["title"])
        title = _PROMO.sub("", base).strip(" -") + (f" ({snd['variant']})" if snd.get("variant") else "")
        lane = (tags or {}).get("lane") or _guess_lane(snd["title"], snd.get("artist") or "", snd.get("niches") or {})
        start = (f"beat hits at {intro:.2f} s after a quiet intro (room for a talking clip)" if intro >= 4
                 else "loud from the start (no quiet intro: lead_fill / bed_lift under a quote)")
        drops = ", ".join(f"{d:.2f} s" for d in info["drops"][:3])
        heard = tags["sound"] if tags else "NOT HEARD: tags guessed from the genre; check by ear"
        note = (f"trending TikTok sound #{snd['rank']} on edit accounts ({snd.get('accounts')} accounts, "
                f"{snd.get('videos')} videos, median {int(snd.get('median_views') or 0):,} views; "
                f"{', '.join(snd.get('niches') or {})}; scan 2026-12-02). {start}; biggest drop at {drop:.2f} s "
                f"(drops {drops}); {str(info['bpm']) + ' bpm; ' if info['bpm'] else ''}{info['dur']:.0f} s. {heard}.")
        entry = {"stem": stem, "title": title, "artist": snd.get("artist") or "", "lane": lane,
                 "moods": (tags or {}).get("moods") or ["hype"], "energy": (tags or {}).get("energy") or 4,
                 "vocals": (tags or {}).get("vocals") or "", "fits": (tags or {}).get("fits") or ["hype", "aura"],
                 "rating": "", "note": note}
        if entry["vocals"] not in musiccatalog.VOCALS:
            entry["vocals"] = "none"
        return entry

    from concurrent.futures import ThreadPoolExecutor, as_completed
    added = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(prepare, stem): stem for stem in todo}
        for fut in as_completed(futs):
            stem, entry = futs[fut], fut.result()
            if entry is None:
                continue
            # re-read before each write: other sessions add songs and used_by marks while this runs
            data = json.loads(musiccatalog.CATALOG.read_text())
            if any(s["stem"] == stem for s in data["songs"]):
                continue
            data["songs"].append(entry)
            bad = musiccatalog.problems(entry, data)
            if bad:
                print(f"{stem}: not catalogued ({'; '.join(bad)})", flush=True)
                continue
            musiccatalog.CATALOG.write_text(musiccatalog._dump(data))  # after each song: an interrupted run keeps it
            added.append(stem)
            print(f"{stem}: {entry['lane']}, {entry['moods']}, e{entry['energy']}, fits {entry['fits']}", flush=True)
    musiccatalog.load.cache_clear()
    return added


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.trendlib")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("-n", type=int, default=100)
    f.add_argument("--dry-run", action="store_true")
    t = sub.add_parser("tag")
    t.add_argument("--no-gemini", action="store_true")
    t.add_argument("--only", nargs="*")
    t.add_argument("--analyze", action="store_true", help="also the beat analysis for bpm (run under heavy)")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        got = fetch(a.n, a.dry_run)
        print(f"{len(got)} new sounds in {LIB}" + ("" if a.dry_run else "; next: heavy python -m edit_engine.trendlib tag"))
    else:
        got = tag(not a.no_gemini, a.only, a.analyze)
        print(f"{len(got)} trending sounds added to the music catalog")
    return 0


if __name__ == "__main__":
    sys.exit(main())

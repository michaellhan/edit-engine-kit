"""Trending sounds on TikTok edit accounts: what the accounts that make our kind of edit post with right now.

The user, 2026-12-02: "your song selection is mostly atrocious stick to trending tiktok audios". So song picking can
be restricted to sounds edit accounts are actually using, measured from public TikTok data fetched by code (the same
rule as `niches/probe.py`: no number typed in from memory or copied from a search snippet).

- `trending_accounts.json`  the edit accounts read (handle + one niche each: anime, nba, f1...), data not code.
- `scan`    each account's latest ~30 videos (yt-dlp flat playlist: post time, views, the sound's title and author),
            videos of the last 45 days kept. Sound names are normalised into a base song key ("EXCALIBUR (Slowed)"
            and "EXCALIBUR" by the same author are one song) while the variant label is kept, since the slowed or sped
            version IS the trending audio. Each song is scored by distinct accounts using it (most weight), videos,
            median and total views, recency and how many niches it crosses. "original sound" posts (a re-upload: the
            real song is unknown) stay out of the ranking and are tallied by niche in `unidentified`, with the
            re-uploaded sounds that several accounts share.
- `trending_sounds.json`    the top ~150 named sounds (committed, small); raw pulls in work/trending/ (git-ignored).
- `trending_rank(title, artist)`  fuzzy match of a catalog song to a trending sound (case, punctuation, feat. and
            slowed/sped labels ignored): its rank and numbers, or None.

    python -m edit_engine.trending scan [--max-accounts N] [--days 45]
    python -m edit_engine.trending list [--niche anime] [-n 30]
    python -m edit_engine.trending rank "Excalibur" "DXVDLYVICE"

Requests go through the probe's machine-wide throttle (one every MIN_INTERVAL_S across processes) and cache. Fails
soft per account; if TikTok starts returning empty listings for many accounts in a row the scan backs off once, then
stops and says so (it never tries to get around a block).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, datetime
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from .config import REPO_ROOT
from .niches import probe

ACCOUNTS_PATH = Path(__file__).with_name("trending_accounts.json")
SOUNDS_PATH = Path(__file__).with_name("trending_sounds.json")
RAW_DIR = REPO_ROOT / "work" / "trending"
PER_ACCOUNT = 30
WINDOW_DAYS = 45
TOP_N = 150
PULL_TTL_S = 12 * 3600          # a re-scan within 12 h reads the cache (trends move; the probe's 3 days is too long)
BLOCK_PAUSE_AFTER = 8           # consecutive empty listings -> pause once
BLOCK_STOP_AFTER = 16           # ... and still empty -> stop the scan (looks blocked)
BLOCK_PAUSE_S = 120
SOURCE = ("yt-dlp flat playlist of each account's public TikTok profile (latest videos: post time, views, sound "
          "title + author), accounts in src/edit_engine/trending_accounts.json")
METHOD = ("videos posted in the last {days} days; one entry per song (base title + overlapping author), variants "
          "(slowed, sped up, remix...) merged and counted; score = 10 x distinct accounts + 2 ln(1 + videos) + "
          "1.5 log10(1 + median views) + log10(1 + total views) + 3 exp(-days since last use / 14) + "
          "1 per extra niche. 'original sound' posts are not ranked (song unknown): see unidentified.")

# "original sound" in the languages TikTok shows it in: a re-upload, the real song is unknown
ORIGINAL_NAMES = (
    "original sound", "original audio", "оригинальный звук", "оригінальний звук", "son original", "sonido original",
    "som original", "suono originale", "originalton", "originalljud", "original lyd", "dźwięk oryginalny",
    "orijinal ses", "suara asli", "lagu asli", "âm thanh gốc", "nhạc nền", "เสียงต้นฉบับ", "原聲", "原声", "オリジナル楽曲",
    "오리지널 사운드", "الصوت الأصلي", "originele audio", "origineel geluid", "alkuperäinen ääni", "původní zvuk",
    "pôvodný zvuk", "sunet original", "eredeti hang", "πρωτότυπος ήχος", "оригинален звук", "originalni zvuk",
    "tunog orihinal", "orihinal na tunog", "الصوت الاصلي", "צליל מקורי", "मूल ध्वनि", "audio originale",
    "oryginalny dźwięk", "оригінальний аудіозапис", "оригинальная аудиозапись", "áudio original", "audio original",
    "originalsound", "原创声音", "原創音樂")

_VARIANT_WORD = re.compile(
    r"\b(slowed|slow(?:ed)?\s*down|sped|speed\s*up|speedup|reverb|nightcore|daycore|remix|rmx|version|edit|"
    r"instrumental|bass\s*boosted|8d|extended|lo-?fi|super|ultra|mega|hyper|phonk|funk|mix|vip|flip|bootleg|"
    r"mashup|remaster(?:ed)?|perfect(?:ly)?|tiktok)\b", re.I)
_FEAT = re.compile(r"^\s*(feat\.?|ft\.?|featuring|with|prod\.?|prod by)\s", re.I)
_GROUP = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_TRAIL = re.compile(r"(?:\s+|\s*[-–—]\s*)((?:super |ultra |mega |hyper )?(?:slowed(?:\s*(?:\+|and|&)?\s*reverb)?|sped\s*up|"
                    r"speed\s*up|nightcore|slowed down))\s*$", re.I)
_DASH = re.compile(r"\s+[-–—]\s+")
_FEAT_TAIL = re.compile(r"\s+(feat\.?|ft\.?|featuring)\s.*$", re.I)
# a release promo in the sound's title ("AGRESSAO Out November 13", "FUNK BATALLA UNRELEASED", "X - out now"): not
# part of the song's name
_PROMO = re.compile(r"(?:\s+out\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?"
                    r"|\s*[-–—|]\s*(?:out\s+now|available\s+now)|\s*[(\[](?:out\s+now|available\s+now|unreleased)[)\]]"
                    r"|\s+unreleased)\s*!*$", re.I)
_ARTIST_SPLIT = re.compile(r"\s*(?:,|&|;|/|\+|\bx\b|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b|\band\b)\s*", re.I)


# ---------------------------------------------------------------- normalisation (pure)

def fold(s: str | None) -> str:
    """Case-, accent- and font-insensitive form: NFKC (math-bold letters -> ASCII), casefold, combining marks off."""
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return s.replace("’", "'").replace("‘", "'").strip()


def _alnum(s: str) -> str:
    """Letters and digits of any script, words separated by one space ('&' -> 'and')."""
    s = fold(s).replace("&", " and ").replace("'", "")
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


@lru_cache(maxsize=1)
def _original_folded() -> tuple[str, ...]:
    return tuple({fold(n) for n in ORIGINAL_NAMES})


def is_original(track: str | None) -> bool:
    """'original sound', 'оригинальный звук - x', 'B5rk - orijinal ses': a re-upload, not a named song."""
    t = fold(track)
    return any(t == n or t.startswith(n + " ") or t.startswith(n + "-") or re.search(r"[-–—]\s*" + re.escape(n) + r"\s*$", t)
               for n in _original_folded())


def canon_variant(label: str) -> str:
    v = " ".join(fold(label).replace("+", " + ").split())
    v = re.sub(r"\bspeed\s*up\b|\bspeedup\b", "sped up", v)
    v = re.sub(r"\bslowed\s*(?:\+|and|&)?\s*reverb\b", "slowed + reverb", v)
    v = re.sub(r"\bslow(?:ed)?\s*down\b", "slowed", v)
    return v.strip(" -")


def split_variant(title: str | None) -> tuple[str, str | None]:
    """'EXCALIBUR (Ultra Slowed)' -> ('EXCALIBUR', 'ultra slowed'); feat. credits dropped; no variant -> None."""
    t = _PROMO.sub("", (title or "").strip())
    variants: list[str] = []

    def group(m: re.Match) -> str:
        inner = m.group(1).strip()
        if _FEAT.match(inner + " "):
            return " "
        if _VARIANT_WORD.search(inner):
            variants.append(inner)
            return " "
        return m.group(0)
    t = _GROUP.sub(group, t)
    parts = _DASH.split(t)
    while len(parts) > 1 and _VARIANT_WORD.search(parts[-1]) and len(parts[-1].split()) <= 5:
        variants.append(parts.pop())
    t = " - ".join(parts)
    m = _TRAIL.search(t)
    if m and m.start() > 0:
        variants.append(m.group(1))
        t = t[:m.start()]
    t = _FEAT_TAIL.sub("", t)
    t = " ".join(t.split()).rstrip(" -–—")
    variant = " ".join(canon_variant(v) for v in variants if canon_variant(v)) or None
    return (t or (title or "").strip()), variant


def title_key(title: str | None) -> str:
    return _alnum(split_variant(title)[0])


def artist_norms(artist: str | list[str] | None) -> frozenset[str]:
    """Each credited name, letters/digits only: 'HARDX, HRXSTAL' -> {'hardx', 'hrxstal'}."""
    names = artist if isinstance(artist, list) else [artist or ""]
    out = set()
    for n in names:
        for part in _ARTIST_SPLIT.split(n or ""):
            k = _alnum(part).replace(" ", "")
            if k:
                out.add(k)
    return frozenset(out)


def artists_overlap(a: frozenset[str], b: frozenset[str]) -> bool:
    return any(x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x)) for x in a for y in b)


# ---------------------------------------------------------------- fetching

def slim(e: dict, handle: str) -> dict:
    """The fields kept from one yt-dlp flat-playlist entry (pure)."""
    artists = e.get("artists") or ([e["artist"]] if e.get("artist") else [])
    vid = e.get("id")
    return {"id": vid, "url": e.get("url") or (f"https://www.tiktok.com/@{handle}/video/{vid}" if vid else None),
            "timestamp": e.get("timestamp"), "views": e.get("view_count"), "likes": e.get("like_count"),
            "track": e.get("track"), "artists": artists, "album": e.get("album"),
            "caption": (e.get("title") or e.get("description") or "")[:160]}


def pull(handle: str, n: int = PER_ACCOUNT, *, ttl: float = PULL_TTL_S) -> dict:
    """An account's latest n videos with their sounds (cached, throttled; fails soft)."""
    handle = probe.handle_of(handle)

    def fetch() -> dict:
        ytdlp = shutil.which("yt-dlp")
        if not ytdlp:
            return {"ok": False, "handle": handle, "error": "yt-dlp not installed"}
        probe._throttle()
        try:
            res = subprocess.run([ytdlp, "--flat-playlist", "-J", "--playlist-end", str(n), "--no-warnings",
                                  f"https://www.tiktok.com/@{handle}"], capture_output=True, text=True, timeout=180)
            listing = json.loads(res.stdout) if res.stdout.strip() else None
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            return {"ok": False, "handle": handle, "error": f"yt-dlp: {type(e).__name__}"}
        entries = [x for x in ((listing or {}).get("entries") or []) if x]
        if not entries:
            return {"ok": False, "handle": handle, "empty": True,
                    "error": f"no videos listed: {(res.stderr or '').strip()[-160:]}"}
        return {"ok": True, "handle": handle, "videos": [slim(x, handle) for x in entries],
                "fetched_at": probe.now_iso(), "source": "yt-dlp flat playlist of the public profile"}
    out = probe._cached(f"trending:{handle}:{n}", fetch, ttl=ttl)
    if out.get("ok"):
        (RAW_DIR / "accounts").mkdir(parents=True, exist_ok=True)
        (RAW_DIR / "accounts" / f"{handle}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def load_accounts(path: Path = ACCOUNTS_PATH) -> list[dict]:
    return json.loads(path.read_text())["accounts"]


# ---------------------------------------------------------------- aggregation (pure)

def _date(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d") if ts else None


def sound_score(accounts: int, videos: int, median_views: float, total_views: float, days_since: float,
                niches: int) -> float:
    return round(10 * accounts + 2 * math.log1p(videos) + 1.5 * math.log10(1 + median_views)
                 + math.log10(1 + total_views) + 3 * math.exp(-max(days_since, 0) / 14) + max(niches - 1, 0), 2)


def _samples(vids: list[dict], k: int = 3) -> list[str]:
    """Up to k video URLs, the most viewed first, one per account before repeating an account."""
    out, used = [], set()
    ranked = sorted(vids, key=lambda v: -(v.get("views") or 0))
    for v in ranked:
        if v["handle"] not in used and v.get("url"):
            out.append(v["url"])
            used.add(v["handle"])
    for v in ranked:
        if len(out) >= k:
            break
        if v.get("url") and v["url"] not in out:
            out.append(v["url"])
    return out[:k]


def _cluster(named: list[dict]) -> list[list[dict]]:
    """Videos of one song: same base title and overlapping authors (union-find inside each title)."""
    by_title: dict[str, list[dict]] = defaultdict(list)
    for v in named:
        by_title[v["tkey"]].append(v)
    clusters = []
    for vids in by_title.values():
        groups: list[tuple[set[str], list[dict]]] = []
        for v in vids:
            hit = [i for i, g in enumerate(groups)
                   if (not v["anorm"] and not g[0]) or artists_overlap(v["anorm"], frozenset(g[0]))]
            if not hit:
                groups.append((set(v["anorm"]), [v]))
                continue
            names, members = groups[hit[0]]
            names.update(v["anorm"])
            members.append(v)
            for i in hit[1:]:
                names.update(groups[i][0])
                members.extend(groups[i][1])
            groups = [g for i, g in enumerate(groups) if i not in hit[1:]]
        clusters.extend(g[1] for g in groups)
    return clusters


def _most_common(values) -> str | None:
    c = Counter(x for x in values if x)
    return c.most_common(1)[0][0] if c else None


def build(pulls: list[dict], accounts: list[dict], *, days: int = WINDOW_DAYS, now: float | None = None,
          top: int = TOP_N) -> dict:
    """Rank the named sounds in the pulls' recent videos (pure: unit-tested on fake entries)."""
    now = now or time.time()
    since = now - days * 86400
    niche_of = {probe.handle_of(a["handle"]): a.get("niche", "other") for a in accounts}
    named, original, unnamed = [], [], 0
    ok = [p for p in pulls if p.get("ok")]
    for p in ok:
        h = p["handle"]
        for v in p.get("videos", []):
            if not v.get("timestamp") or v["timestamp"] < since:
                continue
            row = {"handle": h, "niche": niche_of.get(h, "other"), "url": v.get("url"), "views": v.get("views") or 0,
                   "timestamp": v["timestamp"], "track": v.get("track"), "artists": v.get("artists") or []}
            if not (v.get("track") or "").strip():
                unnamed += 1
            elif is_original(v["track"]):
                original.append(row)
            else:
                base, variant = split_variant(v["track"])
                row |= {"base": base, "variant": variant, "tkey": _alnum(base), "anorm": artist_norms(row["artists"])}
                if row["tkey"]:
                    named.append(row)
                else:
                    unnamed += 1

    sounds = []
    for vids in _cluster(named):
        handles = sorted({v["handle"] for v in vids})
        views = [v["views"] for v in vids]
        last = max(v["timestamp"] for v in vids)
        per_niche = Counter()
        for h in handles:
            per_niche[niche_of.get(h, "other")] += 1
        variants = Counter(v["variant"] or "original" for v in vids)
        top_variant = variants.most_common(1)[0][0]
        artist = _most_common(", ".join(v["artists"]) for v in vids) or ""
        title = _most_common(v["base"] for v in vids) or vids[0]["base"]
        med = statistics.median(views)
        sounds.append({
            "key": f"{_alnum(title)}|{min(artist_norms(artist), default='')}",
            "title": title, "artist": artist, "variant": None if top_variant == "original" else top_variant,
            "variants": dict(variants.most_common()),
            "tracks": [t for t, _ in Counter(v["track"] for v in vids).most_common(3)],
            "accounts": len(handles), "handles": handles, "videos": len(vids),
            "median_views": int(med), "total_views": int(sum(views)),
            "niches": dict(per_niche.most_common()),
            "first_seen": _date(min(v["timestamp"] for v in vids)), "last_seen": _date(last),
            "samples": _samples(vids),
            "score": sound_score(len(handles), len(vids), med, sum(views), (now - last) / 86400, len(per_niche)),
        })
    sounds.sort(key=lambda s: (-s["score"], -s["accounts"], -s["total_views"], s["key"]))
    for i, s in enumerate(sounds, 1):
        s["rank"] = i

    total = len(named) + len(original) + unnamed
    by_niche: dict[str, dict] = {}
    niche_totals = Counter(v["niche"] for v in named + original)
    for n in sorted(niche_totals):
        orig = [v for v in original if v["niche"] == n]
        by_niche[n] = {"videos": niche_totals[n], "original_sound": len(orig),
                       "share": round(len(orig) / max(niche_totals[n], 1), 2), "samples": _samples(orig)}
    # re-uploaded "original sound"s that several accounts share: the audio is trending, the song unknown
    reused: dict[str, list[dict]] = defaultdict(list)
    for v in original:
        author = ", ".join(v["artists"])
        an = artist_norms(author)
        if not an or artists_overlap(an, artist_norms(v["handle"])):
            continue  # the poster's own upload
        reused[_alnum(author).replace(" ", "")].append(v)
    shared = []
    for vids in reused.values():
        handles = sorted({v["handle"] for v in vids})
        if len(handles) < 2:
            continue
        shared.append({"author": _most_common(", ".join(v["artists"]) for v in vids), "accounts": len(handles),
                       "handles": handles, "videos": len(vids),
                       "median_views": int(statistics.median(v["views"] for v in vids)),
                       "niches": dict(Counter(niche_of.get(h, "other") for h in handles).most_common()),
                       "samples": _samples(vids)})
    shared.sort(key=lambda s: (-s["accounts"], -s["videos"], -s["median_views"]))

    return {
        "fetched": datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": SOURCE,
        "method": METHOD.format(days=days),
        "window_days": days,
        "accounts_scanned": len(pulls),
        "accounts_ok": len(ok),
        "accounts_active": len({v["handle"] for v in named + original}),
        "accounts_failed": [{"handle": p.get("handle"), "error": p.get("error")} for p in pulls if not p.get("ok")],
        "videos": total,
        "videos_named_sound": len(named),
        "videos_original_sound": len(original),
        "original_sound_share": round(len(original) / max(total, 1), 3),
        "named_sounds_total": len(sounds),
        "sounds": sounds[:top],
        "unidentified": {"videos": len(original), "share": round(len(original) / max(total, 1), 3),
                         "no_sound_title": unnamed, "by_niche": by_niche, "shared_original_sounds": shared[:30]},
    }


# ---------------------------------------------------------------- scan

def scan(*, max_accounts: int | None = None, days: int = WINDOW_DAYS, per_account: int = PER_ACCOUNT,
         out: Path = SOUNDS_PATH, top: int = TOP_N, log=print) -> dict:
    accounts = load_accounts()[:max_accounts] if max_accounts else load_accounts()
    pulls: list[dict] = []
    empty_run, paused = 0, False
    since = time.time() - days * 86400
    for i, a in enumerate(accounts, 1):
        p = pull(a["handle"], per_account)
        if not p.get("ok") and p.get("empty"):
            empty_run += 1
            if empty_run >= BLOCK_PAUSE_AFTER and not paused:
                log(f"  {empty_run} empty listings in a row: pausing {BLOCK_PAUSE_S} s once (TikTok may be limiting)")
                time.sleep(BLOCK_PAUSE_S)
                paused = True
                p = pull(a["handle"], per_account)
            if not p.get("ok") and empty_run >= BLOCK_STOP_AFTER:
                pulls.append(p)
                log(f"  {empty_run} empty listings in a row after the pause: stopping (looks blocked)")
                pulls.extend({"ok": False, "handle": probe.handle_of(b["handle"]),
                              "error": "skipped: scan stopped, TikTok listings came back empty"}
                             for b in accounts[i:])
                break
        if p.get("ok"):
            empty_run = 0
            vids = p["videos"]
            recent = sum(1 for v in vids if (v.get("timestamp") or 0) >= since)
            log(f"[{i}/{len(accounts)}] @{p['handle']} ({a.get('niche')}): {len(vids)} videos, {recent} in {days} d")
        else:
            log(f"[{i}/{len(accounts)}] @{probe.handle_of(a['handle'])} ({a.get('niche')}): FAILED {p.get('error')}")
        pulls.append(p)
    result = build(pulls, accounts, days=days, top=top)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    full = build(pulls, accounts, days=days, top=10**6)
    (RAW_DIR / "all_sounds.json").write_text(json.dumps(full, ensure_ascii=False, indent=1))
    out.write_text(dump(result))
    trending_sounds.cache_clear()
    return result


def dump(data: dict) -> str:
    """Readable and small: one line per sound / niche / shared sound."""
    lines = ["{"]
    keys = list(data)
    for i, k in enumerate(keys):
        comma = "," if i < len(keys) - 1 else ""
        v = data[k]
        if k == "sounds":
            lines.append('  "sounds": [')
            lines += [f"    {json.dumps(s, ensure_ascii=False)}" + ("," if j < len(v) - 1 else "") for j, s in enumerate(v)]
            lines.append(f"  ]{comma}")
        elif k == "unidentified":
            lines.append('  "unidentified": {')
            uk = list(v)
            for j, kk in enumerate(uk):
                c2 = "," if j < len(uk) - 1 else ""
                vv = v[kk]
                if kk == "by_niche":
                    lines.append('    "by_niche": {')
                    nk = list(vv)
                    lines += [f"      {json.dumps(n)}: {json.dumps(vv[n], ensure_ascii=False)}" + ("," if m < len(nk) - 1 else "")
                              for m, n in enumerate(nk)]
                    lines.append(f"    }}{c2}")
                elif kk == "shared_original_sounds":
                    lines.append('    "shared_original_sounds": [')
                    lines += [f"      {json.dumps(s, ensure_ascii=False)}" + ("," if m < len(vv) - 1 else "")
                              for m, s in enumerate(vv)]
                    lines.append(f"    ]{c2}")
                else:
                    lines.append(f"    {json.dumps(kk)}: {json.dumps(vv, ensure_ascii=False)}{c2}")
            lines.append(f"  }}{comma}")
        else:
            lines.append(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- lookup

@lru_cache(maxsize=1)
def trending_sounds(path: str = str(SOUNDS_PATH)) -> tuple[dict, ...]:
    try:
        return tuple(json.loads(Path(path).read_text()).get("sounds", []))
    except (OSError, json.JSONDecodeError):
        return ()


def trending_rank(title: str, artist: str | None = None, *, sounds=None, min_similarity: float = 0.88) -> dict | None:
    """The trending sound a catalog song is, or None. Case, punctuation, accents, feat. credits and slowed / sped
    labels are ignored. A title-only match needs the exact base title; a fuzzy title needs an overlapping artist;
    an exact title with a different artist is a different song (None)."""
    pool = trending_sounds() if sounds is None else sounds
    tk = title_key(title)
    if not tk:
        return None
    an = artist_norms(artist)
    best: tuple[float, int, dict] | None = None
    for s in pool:
        sk = title_key(s.get("title"))
        sim = 1.0 if sk == tk else SequenceMatcher(None, tk, sk).ratio()
        if sim < min_similarity:
            continue
        sa = artist_norms(s.get("artist"))
        if an and sa:
            if not artists_overlap(an, sa):
                continue
        elif sim < 1.0:
            continue  # no artist to confirm a near-miss title
        cand = (sim, -(s.get("rank") or 10**6), s)
        if best is None or cand[:2] > best[:2]:
            best = cand
    if best is None:
        return None
    s = best[2]
    return {"rank": s.get("rank"), "key": s.get("key"), "title": s.get("title"), "artist": s.get("artist"),
            "variant": s.get("variant"), "accounts": s.get("accounts"), "videos": s.get("videos"),
            "median_views": s.get("median_views"), "score": s.get("score"), "niches": s.get("niches"),
            "last_seen": s.get("last_seen"), "samples": s.get("samples"),
            "match": "exact" if best[0] == 1.0 else "fuzzy", "similarity": round(best[0], 3)}


# ---------------------------------------------------------------- CLI

def _line(s: dict, niche: str | None = None) -> str:
    var = f" [{s['variant']}]" if s.get("variant") else ""
    who = f" - {s['artist']}" if s.get("artist") else ""
    nn = ", ".join(f"{k} {v}" for k, v in (s.get("niches") or {}).items())
    return (f"{s.get('rank', 0):>4}  {s['title']}{who}{var}  | accounts {s['accounts']}, videos {s['videos']}, "
            f"median {s['median_views']:,} | {nn} | last {s.get('last_seen')}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.trending", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="fetch the accounts' recent videos and rank their sounds")
    sc.add_argument("--max-accounts", type=int)
    sc.add_argument("--days", type=int, default=WINDOW_DAYS)
    sc.add_argument("--per-account", type=int, default=PER_ACCOUNT)
    ls = sub.add_parser("list", help="the ranked trending sounds")
    ls.add_argument("--niche")
    ls.add_argument("-n", type=int, default=30)
    ls.add_argument("--multi", action="store_true", help="only sounds used by 2+ accounts")
    rk = sub.add_parser("rank", help="match a song to a trending sound")
    rk.add_argument("title")
    rk.add_argument("artist", nargs="?")
    sub.add_parser("unidentified", help="original-sound tallies by niche and shared re-uploads")
    a = ap.parse_args(argv)

    if a.cmd == "scan":
        r = scan(max_accounts=a.max_accounts, days=a.days, per_account=a.per_account, log=lambda m: print(m, flush=True))
        print(f"\n{r['accounts_ok']}/{r['accounts_scanned']} accounts returned data ({r['accounts_active']} posted in "
              f"{r['window_days']} d); {r['videos']} videos, {r['original_sound_share']:.0%} original sound; "
              f"{r['named_sounds_total']} named sounds -> {SOUNDS_PATH.name} (top {len(r['sounds'])})")
        for s in r["sounds"][:20]:
            print(_line(s))
        return 0
    if a.cmd == "rank":
        print(json.dumps(trending_rank(a.title, a.artist), ensure_ascii=False, indent=1))
        return 0
    data = json.loads(SOUNDS_PATH.read_text()) if SOUNDS_PATH.exists() else {}
    if not data:
        print("no trending_sounds.json yet: run `python -m edit_engine.trending scan`", file=sys.stderr)
        return 1
    if a.cmd == "unidentified":
        print(json.dumps(data.get("unidentified"), ensure_ascii=False, indent=1))
        return 0
    sounds = data.get("sounds", [])
    if a.niche:
        sounds = sorted((s for s in sounds if a.niche in (s.get("niches") or {})),
                        key=lambda s: (-s["niches"][a.niche], s["rank"]))
    if a.multi:
        sounds = [s for s in sounds if s["accounts"] >= 2]
    print(f"fetched {data.get('fetched')}; {data.get('accounts_ok')} accounts, last {data.get('window_days')} days; "
          f"{data.get('original_sound_share', 0):.0%} of videos were 'original sound' (not ranked)")
    for s in sounds[:a.n]:
        print(_line(s, a.niche))
    return 0


if __name__ == "__main__":
    sys.exit(main())

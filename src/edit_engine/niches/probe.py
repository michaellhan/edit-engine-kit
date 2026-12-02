"""Fetch public TikTok metrics for niche research: the only way a number gets into the niche database.

Every metric in `niches/data/niches.json` comes from here, with the time it was fetched, so nothing is
typed in from memory or copied from a search snippet:

- `video(url)`    one video's views / likes / comments / shares / saves, post time, duration, sound,
                  caption + hashtags, and the author's follower count *at fetch time* (from the public
                  video page's embedded JSON).
- `profile(h)`    an account's followers / likes / video count (public profile page).
- `recent(h, n)`  the account's latest n videos with per-video stats (yt-dlp's flat playlist), summarised
                  into repeatability numbers: median views, views per follower, share of videos over
                  thresholds, posting cadence. This is what separates a repeatable small account from a
                  one-off viral hit.

Requests are throttled machine-wide (one every MIN_INTERVAL_S across processes, a lock file in the cache
dir) so several researchers probing at once stay polite, and cached in work/cache/tiktok/ for CACHE_TTL_S.
Fails soft: a video or account that cannot be fetched returns {"ok": False, "error": ...}, never a guess.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import re
import shutil
import statistics
import subprocess
import time
import urllib.request
from datetime import UTC, datetime

from ..config import REPO_ROOT

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
CACHE_DIR = REPO_ROOT / "work" / "cache" / "tiktok"
CACHE_TTL_S = 3 * 24 * 3600
MIN_INTERVAL_S = 1.5
_DATA_RE = re.compile(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', re.S)
VIDEO_RE = re.compile(r"tiktok\.com/@([A-Za-z0-9_.]+)/(?:video|photo)/(\d+)")


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso(ts: int | str | None) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), UTC).strftime("%Y-%m-%d") if ts else None
    except (TypeError, ValueError):
        return None


def handle_of(s: str) -> str:
    s = s.strip()
    m = re.search(r"tiktok\.com/@([A-Za-z0-9_.]+)", s)
    return (m.group(1) if m else s.lstrip("@")).lower()


def _throttle() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(CACHE_DIR / ".throttle", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            last = float(f.read() or 0)
        except ValueError:
            last = 0.0
        wait = last + MIN_INTERVAL_S - time.time()
        if wait > 0:
            time.sleep(wait)
        f.seek(0)
        f.truncate()
        f.write(str(time.time()))
        fcntl.flock(f, fcntl.LOCK_UN)


def _cached(key: str, fn, ttl: float = CACHE_TTL_S) -> dict:
    path = CACHE_DIR / f"{hashlib.sha1(key.encode()).hexdigest()[:20]}.json"
    if path.exists() and time.time() - path.stat().st_mtime < ttl:
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            pass
    out = fn()
    if out.get("ok"):
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False))
    return out


def _page_data(url: str) -> dict:
    _throttle()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
        final = r.geturl()
    m = _DATA_RE.search(html)
    if not m:
        raise ValueError("no embedded data (blocked or page changed)")
    data = json.loads(m.group(1)).get("__DEFAULT_SCOPE__", {})
    data["_final_url"] = final
    return data


def _num(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_video(data: dict, url: str) -> dict:
    """The fields we keep from a video page's embedded JSON (pure: unit-tested on a fixture)."""
    detail = data.get("webapp.video-detail") or {}
    item = (detail.get("itemInfo") or {}).get("itemStruct")
    if not item:
        return {"ok": False, "url": url, "error": f"no item (status {detail.get('statusCode')})"}
    st, au, ast, mu = item.get("stats", {}), item.get("author", {}), item.get("authorStats", {}), item.get("music", {})
    views, followers = _num(st.get("playCount")), _num(ast.get("followerCount"))
    handle = au.get("uniqueId", "")
    return {
        "ok": True,
        "url": f"https://www.tiktok.com/@{handle}/video/{item.get('id')}",
        "id": item.get("id"),
        "handle": handle.lower(),
        "posted": _iso(item.get("createTime")),
        "duration_s": _num((item.get("video") or {}).get("duration")),
        "views": views,
        "likes": _num(st.get("diggCount")),
        "comments": _num(st.get("commentCount")),
        "shares": _num(st.get("shareCount")),
        "saves": _num(st.get("collectCount")),
        "author_followers": followers,
        "author_videos": _num(ast.get("videoCount")),
        "author_verified": bool(au.get("verified")),
        "views_per_follower": round(views / max(followers, 1), 2) if views is not None and followers is not None else None,
        "caption": item.get("desc", ""),
        "hashtags": [c.get("title", "").lower() for c in item.get("challenges", []) if c.get("title")],
        "sound": {"title": mu.get("title"), "author": mu.get("authorName"), "original": mu.get("original"),
                  "id": mu.get("id")},
        "fetched_at": now_iso(),
        "source": "tiktok video page (embedded JSON)",
    }


def video(url: str) -> dict:
    m = VIDEO_RE.search(url)
    key = f"video:{m.group(2)}" if m else f"video:{url}"

    def fetch() -> dict:
        try:
            return parse_video(_page_data(url), url)
        except Exception as e:  # noqa: BLE001 - research probe: report, never guess
            return {"ok": False, "url": url, "error": f"{type(e).__name__}: {e}"}
    return _cached(key, fetch)


def parse_profile(data: dict, handle: str) -> dict:
    ud = data.get("webapp.user-detail") or {}
    info = ud.get("userInfo")
    if not info:
        return {"ok": False, "handle": handle, "error": f"no user (status {ud.get('statusCode')})"}
    u, s = info.get("user", {}), info.get("stats", {})
    return {
        "ok": True,
        "handle": (u.get("uniqueId") or handle).lower(),
        "url": f"https://www.tiktok.com/@{u.get('uniqueId') or handle}",
        "nickname": u.get("nickname"),
        "bio": u.get("signature", ""),
        "verified": bool(u.get("verified")),
        "followers": _num(s.get("followerCount")),
        "likes": _num(s.get("heart")),  # heartCount overflows int32 on big accounts
        "videos": _num(s.get("videoCount")),
        "fetched_at": now_iso(),
        "source": "tiktok profile page (embedded JSON)",
    }


def profile(h: str) -> dict:
    handle = handle_of(h)

    def fetch() -> dict:
        try:
            return parse_profile(_page_data(f"https://www.tiktok.com/@{handle}"), handle)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "handle": handle, "error": f"{type(e).__name__}: {e}"}
    return _cached(f"profile:{handle}", fetch)


def summarize_recent(videos: list[dict], followers: int | None) -> dict:
    """Repeatability numbers over an account's latest videos (pure: unit-tested)."""
    views = [v["views"] for v in videos if v.get("views") is not None]
    if not views:
        return {"n": 0}
    days = [v["timestamp"] for v in videos if v.get("timestamp")]
    span_days = (max(days) - min(days)) / 86400 if len(days) > 1 else None
    q = statistics.quantiles(views, n=4) if len(views) >= 4 else [min(views), statistics.median(views), max(views)]
    f = max(followers or 0, 1)
    return {
        "n": len(views),
        "median_views": int(statistics.median(views)),
        "p25_views": int(q[0]),
        "p75_views": int(q[2]),
        "max_views": max(views),
        "median_views_per_follower": round(statistics.median(views) / f, 2) if followers else None,
        "share_over_100k": round(sum(v >= 100_000 for v in views) / len(views), 2),
        "share_over_1m": round(sum(v >= 1_000_000 for v in views) / len(views), 2),
        "share_over_followers": round(sum(v >= f for v in views) / len(views), 2) if followers else None,
        "posts_per_week": round(len(days) / max(span_days, 1) * 7, 1) if span_days else None,
        "window": [_iso(min(days)), _iso(max(days))] if days else None,
    }


def recent(h: str, n: int = 30) -> dict:
    """Latest n videos of an account (yt-dlp flat playlist) + the profile + repeatability summary."""
    handle = handle_of(h)

    def fetch() -> dict:
        prof = profile(handle)
        ytdlp = shutil.which("yt-dlp")
        if not ytdlp:
            return {"ok": False, "handle": handle, "error": "yt-dlp not installed"}
        _throttle()
        try:
            res = subprocess.run([ytdlp, "--flat-playlist", "-J", "--playlist-end", str(n), "--no-warnings",
                                  f"https://www.tiktok.com/@{handle}"],
                                 capture_output=True, text=True, timeout=180)
            listing = json.loads(res.stdout) if res.stdout.strip() else None
            entries = [e for e in ((listing or {}).get("entries") or []) if e]
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            return {"ok": False, "handle": handle, "profile": prof, "error": f"yt-dlp: {type(e).__name__}"}
        if not entries:
            return {"ok": False, "handle": handle, "profile": prof,
                    "error": f"yt-dlp listed no videos: {(res.stderr or '').strip()[-200:]}"}
        vids = [{
            "url": e.get("url"), "posted": _iso(e.get("timestamp")), "timestamp": e.get("timestamp"),
            "views": e.get("view_count"), "likes": e.get("like_count"), "comments": e.get("comment_count"),
            "shares": e.get("repost_count"), "saves": e.get("save_count"), "duration_s": e.get("duration"),
            "caption": e.get("title") or e.get("description") or "", "sound": e.get("track"),
        } for e in entries]
        followers = prof.get("followers") if prof.get("ok") else None
        return {"ok": True, "handle": handle, "profile": prof, "videos": vids,
                "summary": summarize_recent(vids, followers), "fetched_at": now_iso(),
                "source": "yt-dlp flat playlist of the public profile"}
    return _cached(f"recent:{handle}:{n}", fetch)


def main(argv: list[str]) -> int:
    """`python -m edit_engine.niches probe URL|@handle ...` -> JSON lines (videos: stats; handles: recent)."""
    full = "--full" in argv
    for a in (x for x in argv if x != "--full"):
        if VIDEO_RE.search(a):
            out = video(a)
        else:
            out = recent(a)
            if out.get("ok") and not full:
                out = {k: v for k, v in out.items() if k != "videos"} | {
                    "top": sorted(({"url": v["url"], "views": v["views"], "posted": v["posted"],
                                    "caption": v["caption"][:90], "sound": v["sound"]} for v in out["videos"]),
                                  key=lambda v: -(v["views"] or 0))[:5]}
        print(json.dumps(out, ensure_ascii=False))
    return 0

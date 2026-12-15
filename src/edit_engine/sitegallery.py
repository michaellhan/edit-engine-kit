"""michael-han.com/edits: the public gallery of the best edits, reviewed daily by the user.

The lineup lives in `site_edits.json` (top 10, ranked, then any number of contestants). `build` makes a
web copy and a poster for each edit in the website repo (~/projects/sites/website/edits/v/), drops the files of
edits no longer listed, and writes edits/edits.json, which the page renders. `pull` reads the user's
ratings back from the page's worker (www.michael-han.com/edits/api, key in ~/.edits/token) into
work/feedback/site_edits_ratings.json. See docs/SITE_GALLERY.md for the daily loop.

    heavy .venv/bin/python -m edit_engine.sitegallery build     # encode what changed, write edits.json
                                                                # (--top-only: just the top 10, page lists only them)
    .venv/bin/python -m edit_engine.sitegallery pull            # the user's ratings and notes
    .venv/bin/python -m edit_engine.sitegallery status          # lineup with each edit's rating
    .venv/bin/python -m edit_engine.sitegallery new [N]         # edits/new/: every unrated render (or the N newest)
    .venv/bin/python -m edit_engine.sitegallery rank            # AI-review changed edits, rank Best (siterank.py)
                                                                # (--fresh: review every edit again; --no-fetch)
    .venv/bin/python -m edit_engine.sitegallery bands           # mark letterboxed edits (landscape full screen) + made_at, no encode

The page is open to everyone (the user's call, 2026-11-29: "show everyone everything"): anyone can rate and
compare, and each rating carries a random per-browser id `d` so a stranger's votes can be told apart.

Best and New split every edit on the site (the user, 2026-11-29): New = no verdict and no note; Best = all the
reviewed ones, ranked 50/50 by the user's verdict + how positive their note is and the engine's AI reviewer
(siterank.py). `build` and `new` end with a rank pass; reviewed New-page edits keep their media under v/new/.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINEUP = Path(__file__).with_name("site_edits.json")
OUTPUT = ROOT / "output"
SITE = Path(os.environ.get("EDIT_ENGINE_SITE", Path.home() / "projects" / "sites" / "website"))
GALLERY = SITE / "edits"
MEDIA = GALLERY / "v"
API = "https://www.michael-han.com/edits/api"
RATINGS = ROOT / "work" / "feedback" / "site_edits_ratings.json"
NEW_MEDIA = MEDIA / "new"
NEW_INDEX = RATINGS.with_name("site_new_index.json")  # New-page id -> src (pendingpage reads it)
# The unrated edits whose songs fit, in the order the user should watch them (the user, 2026-12-02, with 270+ unrated:
# "main issue is song ... give me 50 w good songs ... the top 50 and i manual review those"). `new` marks them
# `pick` (rank) + `pick_why`; the page lists them first on New and serves them first in rating rounds.
SONG_PICKS = Path(__file__).with_name("site_song_picks.json")

# Top 10 at 720p; contestants smaller, since the repo carries every file GitHub Pages serves.
TIERS = {"top": (720, 1280, 24), "contestant": (540, 960, 27)}


def load_lineup() -> dict:
    data = json.loads(LINEUP.read_text())
    top, rest = data["top"], data.get("contestants", [])
    if len(top) != 10:
        raise SystemExit(f"site_edits.json: 'top' must list exactly 10 edits, has {len(top)}")
    ids = [e["id"] for e in top + rest]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise SystemExit(f"site_edits.json: duplicate ids {sorted(dupes)}")
    return data


def _probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def _fingerprint(entry: dict, tier: str, src: Path) -> str:
    st = src.stat()
    key = json.dumps([str(src), st.st_size, int(st.st_mtime), entry.get("crop"), entry.get("poster"), TIERS[tier]])
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def encode(entry: dict, tier: str, src: Path, dest: Path) -> None:
    w, h, crf = TIERS[tier]
    vf = (f"crop={entry['crop']}," if entry.get("crop") else "") + f"scale={w}:{h}:flags=lanczos,setsar=1"
    tmp = dest.with_suffix(".tmp.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", vf, "-c:v", "libx264", "-preset", "medium",
         "-crf", str(crf), "-profile:v", "high", "-pix_fmt", "yuv420p", "-threads", "2",
         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)],
        check=True,
    )
    tmp.replace(dest)


POSTER_V = "p2"  # bump when poster picking changes: every poster is made again (and its URL changes)


def _frame_score(video: Path, t: float) -> float:
    """How well one frame reads as a tile: lit (not a black or blown-out flash frame), contrasty and sharp."""
    import numpy as np

    w, h = 90, 160
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                          "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=False).stdout
    if len(raw) < w * h:
        return -1.0
    g = np.frombuffer(raw[: w * h], np.uint8).reshape(h, w).astype(np.float32)
    mean, std = float(g.mean()), float(g.std())
    lap = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]).mean()
    lit = min(1.0, max(0.0, (mean - 22) / 40)) * min(1.0, max(0.0, (235 - mean) / 40))
    return lit * (std / 64 + min(1.0, float(lap) / 18))


def best_poster_time(video: Path, duration: float) -> float:
    """The clearest of 9 frames over 20-80% of the edit (a fixed 40% often landed on a black or flash frame and the
    tile showed an empty box); ties lean to 40%."""
    times = [duration * (0.2 + 0.075 * k) for k in range(9)]
    return max(times, key=lambda t: _frame_score(video, t) - 0.02 * abs(t / max(duration, 0.1) - 0.4))


def poster(entry: dict, tier: str, video: Path, dest: Path, duration: float) -> None:
    t = entry.get("poster")
    t = min(float(t), duration - 0.1) if t is not None else best_poster_time(video, duration)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "4", str(dest)],
        check=True,
    )


def detect_band(video: Path) -> list[float] | None:
    """[top, bottom] (fractions of the height) of a horizontal picture band inside a vertical edit, when most
    frames are letterboxed: the page then offers a TikTok-style landscape full screen that fills the screen with
    the band. None for edits that fill the 9:16 frame. Samples 2 frames a second at 36x64 grey."""
    import numpy as np

    w, h = 36, 64
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps=2,scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    ).stdout
    n = len(raw) // (w * h)
    if not n:
        return None
    rows = np.frombuffer(raw[: n * w * h], np.uint8).reshape(n, h, w).astype(np.float32).mean(axis=2)
    tops, bots, lit = [], [], 0
    for r in rows:
        idx = np.nonzero(r > 30)[0]  # rows with picture (black is ~16 in TV range)
        if not len(idx):
            continue
        lit += 1
        t, b = int(idx[0]), int(idx[-1]) + 1
        if (b - t) / h < 0.43 and t >= 3 and b <= h - 3:  # band at least ~1.3:1 wide
            tops.append(t)
            bots.append(b)
    if lit and len(tops) / lit >= 0.5:
        return [round(float(np.median(tops)) / h, 3), round(float(np.median(bots)) / h, 3)]
    return None


def _made_at(mtime: float) -> str:
    """A render's time as local ISO with the offset, to the second (the page shows it to the minute)."""
    return datetime.fromtimestamp(mtime).astimezone().isoformat(timespec="seconds")


_RENDER_TIMES: dict[int, float] | None = None


def render_time(src: Path) -> float:
    """When `src` was rendered. Files in output/ are often copies made later (sorting output/ on 2026-11-27 gave a
    batch the same 21:19 mtime), so the earliest file of the same size in work/jobs or output/ wins: an mp4 of the
    same byte size is the same render."""
    global _RENDER_TIMES
    if _RENDER_TIMES is None:
        _RENDER_TIMES = {}
        skip = {"public", "clips", "proxies", "frames", "stage", "site-edits", "pending"}
        for root in (ROOT / "work" / "jobs", OUTPUT):
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in skip]
                for name in filenames:
                    if name.endswith(".mp4"):
                        try:
                            st = (Path(dirpath) / name).stat()
                        except OSError:
                            continue
                        if st.st_size > 100_000:
                            t = _RENDER_TIMES.get(st.st_size)
                            _RENDER_TIMES[st.st_size] = st.st_mtime if t is None else min(t, st.st_mtime)
    st = src.stat()
    return min(st.st_mtime, _RENDER_TIMES.get(st.st_size, st.st_mtime))


def bands() -> None:
    """Add `band` (from the web copies already in edits/v/) and the lineup's `made_at` (the source render's
    mtime) to edits.json and new.json, without encoding anything."""
    srcs = {e["id"]: OUTPUT / e["src"] for e in (lambda d: d["top"] + d.get("contestants", []))(load_lineup())}
    for name in ("edits.json", "new.json"):
        f = GALLERY / name
        if not f.exists():
            continue
        m = json.loads(f.read_text())
        for e in m["edits"]:
            if e["id"] in srcs and srcs[e["id"]].exists():
                e["made_at"] = _made_at(render_time(srcs[e["id"]]))
            e["band"] = detect_band(GALLERY / e["video"].split("?")[0])
            if e["band"]:
                print(f"{name}: {e['id']} band {e['band']}")
        f.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")


def build(top_only: bool = False) -> None:
    data = load_lineup()
    MEDIA.mkdir(parents=True, exist_ok=True)
    state_path = MEDIA / ".state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    items, keep = [], set()
    entries = [(e, "top") for e in data["top"]] + ([] if top_only else [(e, "contestant") for e in data.get("contestants", [])])
    for pos, (e, tier) in enumerate(entries, 1):
        src = OUTPUT / e["src"]
        if not src.exists():
            from . import renderclean  # a reviewed render moved to the mini comes back

            try:
                renderclean.restore_render(src, OUTPUT)
            except Exception as exc:  # noqa: BLE001
                print(f"{e['id']}: copying {src.name} back from the mini failed: {exc}")
        if not src.exists():
            raise SystemExit(f"{e['id']}: source missing: {src}")
        video, still = MEDIA / f"{e['id']}.mp4", MEDIA / f"{e['id']}.jpg"
        keep |= {video.name, still.name}
        fp = _fingerprint(e, tier, src)
        if state.get(e["id"]) != fp or not video.exists() or not still.exists():
            print(f"[{pos:2}] encode {e['id']} ({tier})", flush=True)
            encode(e, tier, src, video)
            state[e["id"]] = fp
            state_path.write_text(json.dumps(state, indent=1))
        dur = _probe_duration(video)
        if state.get(e["id"] + ":poster") != fp + POSTER_V or not still.exists():
            poster(e, tier, video, still, dur)
            state[e["id"] + ":poster"] = fp + POSTER_V
        items.append({
            "id": e["id"], "tier": tier, "title": e["title"], "blurb": e.get("blurb", ""), "song": e.get("song", ""),
            "seconds": round(dur, 1), "video": f"v/{video.name}?{fp[:8]}", "poster": f"v/{still.name}?{fp[:8]}{POSTER_V}",
            "made_at": _made_at(render_time(src)), "band": detect_band(video),
        })
    listed = {e["id"] for e in data["top"] + data.get("contestants", [])}
    for f in MEDIA.iterdir():
        if f.suffix in (".mp4", ".jpg") and f.name not in keep and (not top_only or f.stem not in listed):
            print(f"drop {f.name}")
            f.unlink()
    state = {k: v for k, v in state.items() if k.split(":")[0] in listed}
    state_path.write_text(json.dumps(state, indent=1))
    manifest = {"updated": data.get("updated", ""), "edits": items}
    (GALLERY / "edits.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    size = sum(f.stat().st_size for f in MEDIA.iterdir() if f.suffix in (".mp4", ".jpg"))
    print(f"wrote {GALLERY / 'edits.json'}: {len(items)} edits, {size / 1e6:.0f} MB of media")
    rank()


def _get(path: str) -> dict:
    # Cloudflare's bot check answers Python's default user agent with 403.
    headers = {"User-Agent": "edit-engine-sitegallery/1"}
    req = urllib.request.Request(API + path, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def _new_id(rel: str) -> str:
    stem = Path(rel).stem.lower()
    stem = re.sub(r"-preview$", "", stem)
    if stem[:1].isdigit() and len(Path(rel).parts) > 1:  # old time-stamped names ("2203-vertical"): add the folder
        stem = f"{Path(rel).parts[-2]}-{stem}"
    return re.sub(r"[^a-z0-9]+", "-", stem).strip("-")[:100] or "edit"


def _pretty(stem: str) -> str:
    return re.sub(r"-preview$", "", stem).replace("-", " ").replace("_", " ").strip().capitalize()


def new_encoding(landscape: bool) -> tuple[str, list[str]]:
    """(video filter, rate args) of a New page web copy. A vertical edit fills 540x960. A true 16:9 edit (the user
    asked for those, 2026-11-29, after the realizedsanth reference) goes letterboxed into 720x1280 like TikTok's
    feed: detect_band then finds the 720x406 picture and the page offers landscape full screen filling it."""
    if landscape:
        return ("scale=720:-2:flags=lanczos,pad=720:1280:0:(oh-ih)/2:black,setsar=1",
                ["-b:v", "2000k", "-maxrate", "2800k", "-bufsize", "4000k"])
    return ("scale=540:960:force_original_aspect_ratio=increase:flags=lanczos,crop=540:960,setsar=1",
            ["-b:v", "1400k", "-maxrate", "2000k", "-bufsize", "2800k"])


def encode_new(src: Path, dest: Path, landscape: bool = False) -> None:
    """Web copy on the Mac's hardware encoder (VideoToolbox): seconds per edit and almost no CPU, so the New page
    never waits for a heavy slot. See new_encoding for the frame."""
    tmp = dest.with_suffix(".tmp.mp4")
    vf, rate = new_encoding(landscape)
    subprocess.run(
        ["nice", "-n", "10", "ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", vf, "-c:v", "h264_videotoolbox",
         *rate, "-profile:v", "high", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(tmp)],
        check=True,
    )
    tmp.replace(dest)


def song_picks() -> dict[str, tuple[int, str]]:
    """New-page id -> (rank, why) from site_song_picks.json; {} when there is none."""
    try:
        data = json.loads(SONG_PICKS.read_text())
    except (OSError, ValueError):
        return {}
    return {p["id"]: (n, p.get("why", "")) for n, p in enumerate(data.get("picks", []), 1)}


def _render_fp(rel: str, path: Path) -> str:
    """What a v/new web copy was made from: the render's path, size and mtime."""
    st = path.stat()
    return hashlib.sha1(json.dumps([rel, st.st_size, int(st.st_mtime), "vt1400"]).encode()).hexdigest()[:12]


def _new_state() -> dict:
    p = NEW_MEDIA / ".state.json"
    return json.loads(p.read_text()) if p.exists() else {}


def stale_reviewed() -> list[tuple[str, str, Path]]:
    """(id, path under output/, file) of reviewed New-page edits whose render changed since their web copy was made:
    a fixed version under the same name (2026-12-15: eight fixes stayed invisible because reviewed edits were never
    encoded again). Renders moved to the mini are unchanged by definition and skipped."""
    man = GALLERY / "new.json"
    if not (man.exists() and NEW_INDEX.exists()):
        return []
    owner, state, index = _owner(), _new_state(), json.loads(NEW_INDEX.read_text())
    out = []
    for e in json.loads(man.read_text()).get("edits", []):
        rel = index.get(e["id"])
        if rel and _reviewed(owner.get(e["id"])) and (OUTPUT / rel).exists():
            if state.get(e["id"]) != _render_fp(rel, OUTPUT / rel):
                out.append((e["id"], rel, OUTPUT / rel))
    return out


def new(limit: int | None = None) -> None:
    """edits/new/: the newest renders nobody has rated yet (output/pending's list, minus edits already on the
    lineup), on the same Rate / Compare / All page. A rating there takes the edit off this list and off
    output/pending on the next run. Every unrated render is listed unless `limit` caps it (the user, 2026-11-29:
    show all unrated, so nothing drops off before it's rated)."""
    from . import pendingpage

    try:
        pull()  # so edits just rated on the site leave the list
    except Exception as exc:
        print(f"(ratings unavailable: {exc})")
    data = load_lineup()
    on_site = {_new_id(e["src"]) for e in data["top"] + data.get("contestants", [])}
    # New-page edits the user has reviewed (a verdict or a note) stay listed with their media: the page ranks them
    # on Best (siterank) and shows only the unreviewed ones on New.
    owner = _owner()
    old = json.loads((GALLERY / "new.json").read_text()).get("edits", []) if (GALLERY / "new.json").exists() else []
    kept = [e for e in old if _reviewed(owner.get(e["id"])) and e["id"] not in on_site
            and (NEW_MEDIA / f"{e['id']}.mp4").exists() and (NEW_MEDIA / f"{e['id']}.jpg").exists()]
    items = [it for it in pendingpage.pending_items(OUTPUT, site_ratings=RATINGS) if not it.rated_here]
    from . import sitebacklog

    backlog = sitebacklog.ids()  # taken off New so the user has a realistic number to review (sitebacklog.py)
    items = [it for it in items if _new_id(it.rel) not in backlog]
    picked, ids = [], {e["id"] for e in kept}
    for it in items:
        eid = _new_id(it.rel)
        if it.site or eid in on_site or eid in ids or it.seconds < 3:
            continue
        picked.append((eid, it))
        ids.add(eid)
        if limit is not None and len(picked) >= limit:
            break
    NEW_MEDIA.mkdir(parents=True, exist_ok=True)
    state_path = NEW_MEDIA / ".state.json"
    state = _new_state()
    out, index = [], {}
    by_id = {e["id"]: e for e in kept}
    for eid, rel, path in stale_reviewed():  # a fixed version of a reviewed edit: same entry, new web copy
        if eid not in by_id:
            continue
        print(f"[fixed] encode {eid}  <- {rel}", flush=True)
        video, still, fp = NEW_MEDIA / f"{eid}.mp4", NEW_MEDIA / f"{eid}.jpg", _render_fp(rel, path)
        encode_new(path, video, landscape=bool(by_id[eid].get("landscape")))
        poster({}, "contestant", video, still, _probe_duration(video))
        state[eid], state[eid + ":poster"] = fp, fp + POSTER_V
        state_path.write_text(json.dumps(state, indent=1))
        by_id[eid].update(seconds=round(_probe_duration(video), 1), band=detect_band(video),
                          video=f"v/new/{video.name}?{fp[:8]}", poster=f"v/new/{still.name}?{fp[:8]}{POSTER_V}")
    for n, (eid, it) in enumerate(picked, 1):
        fp = _render_fp(it.rel, it.path)
        video, still = NEW_MEDIA / f"{eid}.mp4", NEW_MEDIA / f"{eid}.jpg"
        if state.get(eid) != fp or not video.exists() or not still.exists():
            print(f"[{n:2}] encode {eid}  <- {it.rel}", flush=True)
            encode_new(it.path, video, landscape=bool(it.width and it.height and it.width > it.height))
            state[eid] = fp
            state_path.write_text(json.dumps(state, indent=1))
        if state.get(eid + ":poster") != fp + POSTER_V or not still.exists():
            poster({}, "contestant", video, still, _probe_duration(video))
            state[eid + ":poster"] = fp + POSTER_V
            state_path.write_text(json.dumps(state, indent=1))
        title = it.topic or _pretty(it.path.stem)
        blurb = it.title if it.title and it.title != title else ""
        when = time.strftime("%b %d", time.localtime(it.mtime))
        made_at = _made_at(render_time(it.path))  # page shows local time
        landscape = bool(it.width and it.height and it.width > it.height)
        out.append({"id": eid, "tier": "new", "title": title, "blurb": blurb, "song": it.song, "made": when,
                    "made_at": made_at, "band": detect_band(video), **({"landscape": True} if landscape else {}),
                    "seconds": round(it.seconds or _probe_duration(video), 1),
                    "video": f"v/new/{video.name}?{fp[:8]}", "poster": f"v/new/{still.name}?{fp[:8]}{POSTER_V}"})
        index[eid] = it.rel
    keep = {f"{eid}.{x}" for eid in ids for x in ("mp4", "jpg")}
    for f in NEW_MEDIA.iterdir():
        if f.suffix in (".mp4", ".jpg") and f.name not in keep:
            f.unlink()
    state_path.write_text(json.dumps({k: v for k, v in state.items() if k in ids}, indent=1))
    picks = song_picks()
    for e in out:
        if e["id"] in picks:
            e["pick"], e["pick_why"] = picks[e["id"]]
    for e in kept:  # reviewed: off New, so no longer a pick
        e.pop("pick", None)
        e.pop("pick_why", None)
    out += kept
    old_index = json.loads(NEW_INDEX.read_text()) if NEW_INDEX.exists() else {}
    NEW_INDEX.parent.mkdir(parents=True, exist_ok=True)
    NEW_INDEX.write_text(json.dumps({**old_index, **index}, indent=1) + "\n")  # keep old ids: their ratings still count
    manifest = {"updated": time.strftime("%Y-%m-%d %H:%M"), "unrated_total": len(items), "backlog": len(backlog),
                "edits": out}
    (GALLERY / "new.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    size = sum(f.stat().st_size for f in NEW_MEDIA.iterdir() if f.suffix in (".mp4", ".jpg"))
    print(f"wrote {GALLERY / 'new.json'}: {len(out) - len(kept)} of {len(items)} unrated renders + {len(kept)} "
          f"reviewed (ranked on Best), {size / 1e6:.0f} MB of media")
    rank(fetch=False)


def pull() -> dict:
    data = _get("/ratings")
    RATINGS.parent.mkdir(parents=True, exist_ok=True)
    RATINGS.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(data.get('ratings', {}))} rated, {len(data.get('picks', []))} head-to-head picks, "
          f"{len(data.get('history', []))} changes -> {RATINGS}")
    return data


def standings(picks: list[dict]) -> list[tuple[str, int, int]]:
    """Head-to-head record per edit from the Compare mode's picks, best first (wins - losses, then wins)."""
    rec: dict[str, list[int]] = {}
    for p in picks:
        w, lose = p["w"], (p["b"] if p["w"] == p["a"] else p["a"])
        rec.setdefault(w, [0, 0])[0] += 1
        rec.setdefault(lose, [0, 0])[1] += 1
    return sorted(((k, v[0], v[1]) for k, v in rec.items()), key=lambda x: (x[2] - x[1], -x[1]))


def _owner() -> dict[str, dict]:
    """The user's own ratings (their browsers only, siteratings.py) from the last pull."""
    from . import siteratings

    try:
        return siteratings.owner_ratings(json.loads(RATINGS.read_text()))
    except (OSError, ValueError):
        return {}


def _reviewed(r: dict | None) -> bool:
    return bool(r and (r.get("r") or (r.get("note") or "").strip()))


def rank(fetch: bool = True, fresh: bool = False, show: bool = False) -> dict[str, float]:
    """Best = every reviewed edit, ranked 50/50 by the user's verdict + note mood and the engine's AI reviewer
    (siterank.py); writes `ai` and `mood` into edits.json and new.json. New = the unreviewed rest (the page splits)."""
    from . import siterank

    if fetch:
        try:
            pull()
        except Exception as exc:  # rank from the last pull
            print(f"(ratings unavailable: {exc})")
    owner = _owner()
    scores = siterank.rank(GALLERY, owner, fresh=fresh)
    if show:
        titles = {}
        for name in ("edits.json", "new.json"):
            if (GALLERY / name).exists():
                titles.update({e["id"]: e["title"] for e in json.loads((GALLERY / name).read_text())["edits"]})
        siterank.print_ranking(scores, owner, titles)
    return scores


def status(fetch: bool = True) -> None:
    data = load_lineup()
    ratings, picks = {}, []
    if fetch:
        try:
            pulled = pull()
            ratings, picks = pulled.get("ratings", {}), pulled.get("picks", [])
        except Exception as exc:  # the page still works offline; show the lineup anyway
            print(f"(ratings unavailable: {exc})")
            if RATINGS.exists():
                ratings = json.loads(RATINGS.read_text()).get("ratings", {})
    if fetch:
        # The user's explicit rerender asks (michael-han.com/edits/queue/), in their order: work these first.
        from . import sitequeue

        try:
            q = sitequeue.pull()
            print(f"\nRERENDER QUEUE ({len(sitequeue.actionable(q))} to work, top first; "
                  "`python -m edit_engine.sitequeue next` / start / done)")
            sitequeue.show(q, finished=0)
        except (Exception, SystemExit) as exc:
            print(f"(rerender queue unavailable: {exc})")
    for label, group in (("TOP 10", data["top"]), ("CONTESTANTS", data.get("contestants", []))):
        print(f"\n{label}")
        for i, e in enumerate(group, 1):
            r = ratings.get(e["id"], {})
            note = (r.get("note") or "").replace("\n", " ")
            print(f"{i:3}. {e['id']:<40} {r.get('r') or '-':<5} {note[:90]}")
    index = json.loads(NEW_INDEX.read_text()) if NEW_INDEX.exists() else {}
    rated_new = [(k, ratings[k]) for k in index if ratings.get(k, {}).get("r") or ratings.get(k, {}).get("note")]
    if rated_new:
        print("\nNEW PAGE (rated)")
        for k, r in rated_new:
            note = (r.get("note") or "").replace("\n", " ")
            print(f"     {k:<40} {r.get('r') or '-':<5} {note[:90]}  [{index[k]}]")
    if picks:
        print("\nHEAD TO HEAD (Compare mode)")
        for i, (k, w, lose) in enumerate(standings(picks), 1):
            print(f"{i:3}. {k:<40} {w}-{lose}")
    # Lines the user marked as meant for all edits: rules for the whole engine (userrules.py).
    from . import userrules

    changed = userrules.sync(fetch=False, quiet=True)
    act = userrules.active()
    if act:
        print("\nSTANDING RULES (from notes marked for all edits; every prompt and spec follows them)")
        for r in act:
            new = " NEW" if r in changed else ""
            flag = "" if r.get("curated") and not r.get("review") else "  (uncurated: `userrules set ID ...`)"
            print(f"  [{r['id']}]{new} {r['statement']}{flag}")


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "status"
    if cmd == "build":
        build(top_only="--top-only" in argv)
    elif cmd == "bands":
        bands()
    elif cmd == "pull":
        pull()
    elif cmd == "new":
        new(int(argv[1]) if len(argv) > 1 else None)
    elif cmd == "status":
        status()
    elif cmd == "rank":
        rank(fetch="--no-fetch" not in argv, fresh="--fresh" in argv, show=True)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

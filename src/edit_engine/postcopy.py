"""Full-quality "post copies" of every edit on michael-han.com/edits, so the user can post one from their iPhone.

The user (2026-12-08): "make easy way to download and post like if i see a good one on phone i can almost
immediately post it". The site's web copies are review copies (540x960 at 1.4 Mb/s on New, 720p on Best), too soft
to post. So each edit listed in edits.json / new.json also gets its full-quality file in the R2 bucket edits-media,
key edits/post/<id>.mp4, served at www.michael-han.com/edits/post/<id>.mp4 by the edits-media worker
(~/projects/sites/website/.edits/media). The page's Post button fetches it and hands it to the phone's share sheet
(TikTok, Instagram, Save Video) with a caption already copied. Not in git: the website repo is 7 GB already.

What goes up, from the render in output/ (a render renderclean moved to the mini is read there, not restored):
- h264 / yuv420p, at most 1920 px, at most REMUX_MAX_MB, AAC or no audio: the render itself, remuxed with
  +faststart and its metadata stripped (no quality lost);
- anything else (HEVC, ProRes, 4K, a huge CRF 10 final, a lineup entry with a crop): re-encoded with VideoToolbox
  to fit 1080x1920 (1920x1080 for 16:9) at up to 16 Mb/s, kept under the worker's 100 MB request cap.
A 540x960 preview goes up as it is; the page labels it "preview quality".

State: work/feedback/site_post_copies.json {id: fingerprint (render path, size, mtime, crop, VERSION)}; a rerender
(new size / mtime) uploads again at the same URL (served no-cache, so phones see the new one). Edits no longer on
the site lose their post copy. Uploads use ~/.edits/engine-token (the edits-media worker checks its SHA-256).

    .venv/bin/python -m edit_engine.postcopy sync [--budget S] [--max N] [--only ID]   # upload what's missing
    .venv/bin/python -m edit_engine.postcopy status                                     # what's up, what isn't

tools/newpage_refresh.sh runs `sync --budget 100` every tick (launchd local.edits-new, every 3 min), so a new edit's
post copy is up a few minutes after it reaches the New page.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
STATE = ROOT / "work" / "feedback" / "site_post_copies.json"
TMP = ROOT / "work" / "tmp_post"
LOCK = ROOT / "work" / ".postcopy.lock"
TOKEN = Path.home() / ".edits" / "engine-token"
SITE = os.environ.get("EDIT_ENGINE_POST_SITE", "https://www.michael-han.com")
VERSION = 1  # bump when the copy's encoding changes: every post copy goes up again
REMUX_MAX_MB = 85
MAX_BYTES = 99 * 1024 * 1024  # the worker refuses request bodies over 100 MB
UA = {"User-Agent": "edit-engine-postcopy/1"}


# ---------------------------------------------------------------- what the site lists
def site_entries() -> list[dict]:
    """Every edit on the site with its render: [{id, rel, crop, title}], the ones most likely posted first
    (loved, then OK, then unrated newest first, then the rest)."""
    from . import sitegallery as sg

    lineup = json.loads(sg.LINEUP.read_text())
    srcs = {e["id"]: (e["src"], e.get("crop")) for e in lineup.get("top", []) + lineup.get("contestants", [])}
    try:
        index = json.loads(sg.NEW_INDEX.read_text())
    except (OSError, ValueError):
        index = {}
    owner = sg._owner()
    out, seen = [], set()
    for name in ("edits.json", "new.json"):
        try:
            listed = json.loads((sg.GALLERY / name).read_text()).get("edits", [])
        except (OSError, ValueError):
            continue
        for e in listed:
            eid = e["id"]
            if eid in seen:
                continue
            rel, crop = srcs.get(eid) or (index.get(eid), None)
            if not rel:
                continue
            seen.add(eid)
            out.append({"id": eid, "rel": rel, "crop": crop, "title": e.get("title", eid),
                        "made_at": e.get("made_at", ""), "verdict": (owner.get(eid) or {}).get("r", "")})
    order = {"love": 0, "ok": 1, "": 2, "no": 3}
    out.sort(key=lambda x: x["made_at"], reverse=True)
    out.sort(key=lambda x: order.get(x["verdict"], 2))
    return out


def fingerprint(rel: str, size: int, mtime: float, crop) -> str:
    return hashlib.sha1(json.dumps([rel, size, int(mtime), crop, VERSION]).encode()).hexdigest()[:12]


_MINI: dict | None = None


def _mini_entry(rel: str) -> dict | None:
    global _MINI
    if _MINI is None:
        from . import renderclean

        _MINI = renderclean.read_manifest(OUTPUT)
    return _MINI.get(rel)


def locate(rel: str) -> tuple[Path | None, int, float, bool]:
    """(path here or None, size, mtime, on_mini) of a render; size/mtime come from renderclean's manifest when the
    file is on the mini, so the fingerprint is the same either way."""
    p = OUTPUT / rel
    if p.exists():
        st = p.stat()
        return p, st.st_size, st.st_mtime, False
    m = _mini_entry(rel)
    if m:
        return None, int(m.get("bytes") or 0), float(m.get("mtime") or 0), True
    return None, 0, 0.0, False


def fetch_from_mini(rel: str, dest: Path) -> Path:
    from . import drivestore
    from .assetclean import mini_host
    from .renderclean import MINI_REPO, _ssh_opts

    h = mini_host()
    if not h:
        raise RuntimeError("the mini doesn't answer ssh")
    drivestore.ensure_on_mini(h, {drivestore.OUTPUT: [rel]})  # an old render the mini put in Google Drive
    r = subprocess.run(["rsync", "-a", "-e", "ssh " + " ".join(_ssh_opts()), f"{h}:{MINI_REPO}/output/{rel}",
                        str(dest)], capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"rsync from the mini failed: {r.stderr.strip()[-300:]}")
    return dest


# ---------------------------------------------------------------- making the copy
def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,pix_fmt,width,height:format=duration,size",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    fmt = d.get("format", {})
    return {"vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"), "w": int(v.get("width") or 0),
            "h": int(v.get("height") or 0), "acodec": a.get("codec_name") if a else None,
            "duration": float(fmt.get("duration") or 0), "size": int(fmt.get("size") or path.stat().st_size)}


def can_remux(info: dict, crop) -> bool:
    return (not crop and info["vcodec"] == "h264" and info["pix_fmt"] == "yuv420p"
            and max(info["w"], info["h"]) <= 1920 and info["size"] <= REMUX_MAX_MB * 1e6
            and info["acodec"] in (None, "aac"))


def encode_args(info: dict, crop) -> list[str]:
    """ffmpeg output args for a re-encoded post copy: fits 1080x1920 (or 1920x1080), at most 16 Mb/s and small
    enough for the worker's request cap."""
    land = info["w"] > info["h"]
    bw, bh = (1920, 1080) if land else (1080, 1920)
    vf = (f"crop={crop}," if crop else "") + (
        f"scale='min({bw},iw)':'min({bh},ih)':force_original_aspect_ratio=decrease:flags=lanczos,"
        "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1")
    dur = max(info["duration"], 1.0)
    kbps = int(min(16000, (MAX_BYTES * 0.92 * 8 / 1000) / dur - 256))
    return ["-vf", vf, "-c:v", "h264_videotoolbox", "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.25)}k",
            "-bufsize", f"{kbps * 2}k", "-profile:v", "high", "-pix_fmt", "yuv420p", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "aac", "-b:a", "256k"]


def make_copy(src: Path, dest: Path, crop=None) -> dict:
    info = probe(src)
    base = ["nice", "-n", "10", "ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
            "-map_metadata", "-1", "-map_chapters", "-1"]
    how = "remux" if can_remux(info, crop) else "encode"
    args = ["-c", "copy"] if how == "remux" else encode_args(info, crop)
    subprocess.run(base + args + ["-movflags", "+faststart", str(dest)], check=True, capture_output=True,
                   timeout=1800)
    out = probe(dest)
    if out["size"] > MAX_BYTES:  # a remux right at the line, or a bitrate overshoot: once more, smaller
        info["duration"] *= out["size"] / (MAX_BYTES * 0.85)
        subprocess.run(base + encode_args(info, crop) + ["-movflags", "+faststart", str(dest)], check=True,
                       capture_output=True, timeout=1800)
        out, how = probe(dest), "encode"
    return {**out, "how": how}


# ---------------------------------------------------------------- the bucket
def _token() -> str:
    return TOKEN.read_text().strip()


def _req(path: str, *, method="GET", data=None, headers=None, timeout=60):
    req = urllib.request.Request(SITE + path, data=data, method=method,
                                 headers={**UA, "Authorization": f"Bearer {_token()}", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def upload(eid: str, f: Path, meta: dict) -> dict:
    import base64
    import urllib.parse

    body = f.read_bytes()
    q = urllib.parse.urlencode({"id": eid, **{k: v for k, v in meta.items() if v}})
    md5 = base64.b64encode(hashlib.md5(body).digest()).decode()
    for attempt in range(3):
        try:
            return _req(f"/edits/post/_put?{q}", method="PUT", data=body, timeout=600,
                        headers={"content-type": "video/mp4", "content-md5": md5})
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == 2:
                raise
            print(f"  upload retry ({exc})", flush=True)
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def remote_list() -> dict[str, dict]:
    return _req("/edits/post/_list").get("posts", {})


def remote_delete(ids: list[str]) -> None:
    if ids:
        _req("/edits/post/_delete", method="POST", data=json.dumps({"ids": ids}).encode(),
             headers={"content-type": "application/json"})


# ---------------------------------------------------------------- sync
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1) + "\n")
    tmp.replace(STATE)


def sync(budget: float | None = None, limit: int | None = None, only: str | None = None,
         verify: bool = False) -> dict:
    """Upload the post copy of every listed edit whose render changed or that has none; drop the ones off the site.
    Stops starting new uploads after `budget` seconds or `limit` uploads. Returns counts."""
    if config.standalone() or not TOKEN.exists():
        return {"skipped": "no engine token (standalone copy?)"}
    import fcntl  # this setup only (macOS); a standalone copy returned above

    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"skipped": "another sync is running"}
        return _sync(budget, limit, only, verify)


def _sync(budget, limit, only, verify) -> dict:
    t0 = time.time()
    state = load_state()
    if verify:
        have = remote_list()
        state = {k: v for k, v in state.items() if k in have and v.get("fp") == have[k].get("fp")}
        save_state(state)
    entries = site_entries()
    if only:
        entries = [e for e in entries if e["id"] == only]
    done = failed = 0
    TMP.mkdir(parents=True, exist_ok=True)
    for e in entries:
        if (budget is not None and time.time() - t0 > budget) or (limit is not None and done >= limit):
            break
        path, size, mtime, on_mini = locate(e["rel"])
        if not size:
            continue  # render gone (deleted / superseded): nothing to post
        fp = fingerprint(e["rel"], size, mtime, e["crop"])
        if state.get(e["id"], {}).get("fp") == fp:
            continue
        with tempfile.TemporaryDirectory(dir=TMP) as td:
            try:
                if path is None:
                    if not on_mini:
                        continue
                    path = fetch_from_mini(e["rel"], Path(td) / "src.mp4")
                dest = Path(td) / f"{e['id']}.mp4"
                info = make_copy(path, dest, e["crop"])
                upload(e["id"], dest, {"w": str(info["w"]), "h": str(info["h"]), "fp": fp, "src": e["rel"][-180:]})
            except Exception as exc:  # noqa: BLE001 - one bad render must not stop the rest
                failed += 1
                print(f"post copy {e['id']}: failed: {exc}", flush=True)
                continue
        state[e["id"]] = {"fp": fp, "w": info["w"], "h": info["h"], "mb": round(info["size"] / 1e6, 1),
                          "how": info["how"], "t": time.strftime("%Y-%m-%dT%H:%M:%S")}
        save_state(state)
        done += 1
        print(f"post copy {e['id']}: {info['w']}x{info['h']} {info['size'] / 1e6:.1f} MB ({info['how']})", flush=True)
    gone = []
    if not only:
        listed = {e["id"] for e in site_entries()}
        gone = [k for k in state if k not in listed]
        # A broken manifest read must not wipe the bucket: at most 40 or a quarter at once.
        if gone and listed and len(gone) <= max(40, len(state) // 4):
            try:
                remote_delete(gone)
                for k in gone:
                    state.pop(k, None)
                save_state(state)
            except Exception as exc:  # noqa: BLE001
                print(f"post copy cleanup failed: {exc}")
                gone = []
        else:
            gone = []
    left = 0
    for e in entries:
        _, size, mtime, _ = locate(e["rel"])
        left += bool(size) and state.get(e["id"], {}).get("fp") != fingerprint(e["rel"], size, mtime, e["crop"])
    return {"uploaded": done, "failed": failed, "removed": len(gone), "left": left}


def status() -> None:
    state = load_state()
    entries = site_entries()
    up = [e for e in entries if e["id"] in state]
    print(f"{len(up)} of {len(entries)} edits on the site have a post copy "
          f"({sum(state[e['id']].get('mb', 0) for e in up) / 1000:.1f} GB)")
    for e in entries:
        s = state.get(e["id"])
        where = "mini" if locate(e["rel"])[3] else ("here" if locate(e["rel"])[0] else "missing")
        print(f"  {'up ' if s else '-- '} {e['id']:60} {e['verdict'] or '-':4} "
              f"{(str(s['w']) + 'x' + str(s['h']) + ' ' + str(s['mb']) + ' MB') if s else where}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="edit_engine.postcopy", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync")
    s.add_argument("--budget", type=float, help="seconds; no new upload starts after it")
    s.add_argument("--max", type=int, help="at most this many uploads")
    s.add_argument("--only", help="just this edit id")
    s.add_argument("--verify", action="store_true", help="check the bucket first (re-upload what it lacks)")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "sync":
        r = sync(a.budget, a.max, a.only, a.verify)
        if r.get("uploaded") or r.get("failed") or r.get("removed") or (r.get("skipped") and not a.budget):
            print(f"post copies: {r}")
    else:
        status()


if __name__ == "__main__":
    main(sys.argv[1:])

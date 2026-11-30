"""One review page for every render the user has not rated yet: output/pending/review.html.

Sessions leave renders all over output/ (unreviewed/<topic>/, the style folders, previews-not-finalized/, loose
files). This page gathers each one once (hard links are one edit), newest first, with what is known about it:
the title and known flaws from its folder's own review.html, the topic, style and song from its job's plan.json,
its length and size, and whether it is on the michael-han.com/edits lineup. Rating it here (love / ok / no + a
note, reviewpage's snippet) saves to output/pending/ratings.json when served; an edit rated anywhere else
(another folder's ratings.json, the site gallery) leaves the page, and one rated here moves to a closed
"rated here" list at the bottom so the rating stays editable.

    .venv/bin/python -m edit_engine.reviewpage pending output/   # rebuild the page
    .venv/bin/python -m edit_engine.reviewpage serve output/     # http://127.0.0.1:8780/pending/ (rebuilt on load)
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from .siteratings import owner_ratings

PAGE_DIR = "pending"
VIDEO_EXT = {".mp4", ".mov", ".webm", ".m4v"}
# Not edits to review: the corpus archive, music rating pages, the site gallery's copies, downscaled duplicates,
# replaced renders, and the morning cuts the user already reviewed in chat (2026-11-27).
SKIP_DIRS = {"archive", "music-taste", "music-taste-2", "music-pairing", "site-edits", PAGE_DIR, "small",
             "superseded", "earlier", "clips"}
# Organised finals from before output/ was sorted (2026-11-27 21:20) were reviewed in chat; anything older than
# this counts only when it still sits in unreviewed/ or previews-not-finalized/.
REVIEWED_BEFORE = time.mktime((2026, 11, 28, 0, 0, 0, 0, 0, -1))
PENDING_DIRS = ("unreviewed", "previews-not-finalized")


@dataclass
class Item:
    path: Path  # the copy the page links (an organised folder beats unreviewed/)
    rel: str  # relative to output/
    mtime: float
    size: int
    ino: tuple[int, int]
    others: list[str] = field(default_factory=list)  # other paths of the same file
    title: str = ""
    meta: str = ""
    flaw: str = ""
    notes: str = ""
    page: str = ""  # the folder review page that describes it
    topic: str = ""
    style: str = ""
    song: str = ""
    job: str = ""
    seconds: float = 0.0
    width: int = 0
    height: int = 0
    site: str = ""
    rated_here: dict | None = None

    @property
    def group(self) -> str:
        parts = Path(self.rel).parts[:-1]
        if parts and parts[0] in PENDING_DIRS:
            parts = parts[1:]
        return "/".join(parts) or "new"


def _ino(p: Path) -> tuple[int, int]:
    """A file's identity: size + whole-second mtime. Hard links share it, and so do copies that kept their mtime
    (several output/ files are copies of a job's render, not links)."""
    st = p.stat()
    return st.st_size, int(st.st_mtime)


def _not_an_edit(name: str) -> bool:
    """`edit-engine demo` writes output/demo-<style>.mp4 from synthetic gradient footage and a synthesized track:
    a pipeline check, never an edit to rate (the user, 2026-11-29: "why is this unfinished thing demo for me to
    rate in new")."""
    return name.startswith("demo-")


def _skipped(rel: Path) -> bool:
    return any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1])


def collect(root: Path) -> list[Item]:
    """Every video under `root` once (by identity, _ino), preferring a path outside unreviewed/ and then the shortest."""
    by_ino: dict[tuple[int, int], list[Path]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirnames[:] = [d for d in dirnames if not _skipped(rel_dir / d / "x")]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix.lower() in VIDEO_EXT and not name.startswith(".") and not _not_an_edit(name):
                try:
                    by_ino.setdefault(_ino(p), []).append(p)
                except OSError:
                    continue
    items = []
    for ino, paths in by_ino.items():
        paths.sort(key=lambda p: (p.relative_to(root).parts[0] in PENDING_DIRS, len(str(p)), str(p)))
        best = paths[0]
        try:
            st = best.stat()
        except OSError:  # moved or deleted while we walked (renderclean, a session tidying output/)
            continue
        rels = [str(p.relative_to(root)) for p in paths]
        if st.st_mtime < REVIEWED_BEFORE and not any(r.split("/")[0] in PENDING_DIRS for r in rels):
            continue
        items.append(Item(path=best, rel=rels[0], mtime=st.st_mtime, size=st.st_size, ino=ino, others=rels[1:]))
    return items


def rated_elsewhere(root: Path, site_ratings: Path | None) -> tuple[set[tuple[int, int]], dict[str, dict]]:
    """(identities rated on any other review page or the site gallery, this page's own ratings by src)."""
    rated: set[tuple[int, int]] = set()
    here: dict[str, dict] = {}
    for f in root.rglob("ratings.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8")).get("ratings", {})
        except (OSError, ValueError, AttributeError):
            continue
        if f.parent == root / PAGE_DIR:
            here = {k: v for k, v in data.items() if isinstance(v, dict) and v.get("r")}
            continue
        for src, d in data.items():
            p = (f.parent / src)
            if isinstance(d, dict) and d.get("r") and p.is_file():
                rated.add(_ino(p))
    lineup = _site_lineup()
    if site_ratings and site_ratings.exists():
        try:
            sr = owner_ratings(json.loads(site_ratings.read_text(encoding="utf-8")))  # a stranger's rating keeps it queued
        except (OSError, ValueError):
            sr = {}
        # The site's New page (sitegallery new) rates renders by their own ids: id -> src in site_new_index.json.
        try:
            new_index = json.loads(site_ratings.with_name("site_new_index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            new_index = {}
        for eid, d in sr.items():
            src = lineup.get(eid, {}).get("src") or new_index.get(eid)
            if isinstance(d, dict) and d.get("r") and src and (root / src).is_file():
                rated.add(_ino(root / src))
    return rated, here


def _site_lineup() -> dict[str, dict]:
    f = Path(__file__).with_name("site_edits.json")
    try:
        data = json.loads(f.read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for tier, label in (("top", "site top 10"), ("contestants", "site contestant")):
        for i, e in enumerate(data.get(tier, []), 1):
            out[e["id"]] = {"src": e.get("src", ""), "label": f"{label} #{i}"}
    return out


_VIDEO_SRC = re.compile(r"<video[^>]*\ssrc=\"([^\"]+)\"[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")
_SNIPPET = re.compile(r"<!-- ee-ratings:start -->.*?<!-- ee-ratings:end -->", re.S)


def _text(fragment: str, limit: int = 400) -> str:
    s = " ".join(html.unescape(_TAG.sub(" ", fragment)).split())
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def _cls(body: str, name: str) -> str:
    m = re.search(rf"<(p|div|span)[^>]*class=\"?{name}\"?[^>]*>(.*?)</\1>", body, re.S | re.I)
    return _text(m.group(2)) if m else ""


def folder_notes(root: Path) -> dict[tuple[int, int], dict]:
    """What the folder review pages say about each video they play: title, meta line, known flaws. Each video's
    text is whatever follows its <video> tag up to the next video or the end of its card (pages differ)."""
    out: dict[tuple[int, int], dict] = {}
    for page in sorted(root.rglob("review.html")):
        if page.parent == root / PAGE_DIR or _skipped(page.relative_to(root)):
            continue
        try:
            doc = _SNIPPET.sub("", page.read_text(encoding="utf-8"))
        except OSError:
            continue
        hits = list(_VIDEO_SRC.finditer(doc))
        for i, m in enumerate(hits):
            p = page.parent / html.unescape(m.group(1))
            if not p.is_file():
                continue
            body = doc[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(doc)]
            body = re.split(r"</article>|<div class=\"?card", body, maxsplit=1, flags=re.I)[0]
            head = re.search(r"<h[23][^>]*>(.*?)</h[23]>", body, re.S)
            out.setdefault(_ino(p), {"title": _text(head.group(1), 120) if head else "", "meta": _cls(body, "meta"),
                                     "flaw": _cls(body, "flaw"), "page": str(page.relative_to(root)),
                                     "notes": _text(" · ".join(re.findall(r"<li[^>]*>(.*?)</li>", body, re.S)))})
    return out


def job_index(jobs: Path) -> dict[tuple[int, int], Path]:
    """Rendered videos in work/jobs by identity (output/ files are hard links or copies of them)."""
    out: dict[tuple[int, int], Path] = {}
    if not jobs.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(jobs):
        dirnames[:] = [d for d in dirnames if d not in ("public", "clips", "proxies", "frames", "stage")]
        for name in filenames:
            if name.endswith(".mp4"):
                p = Path(dirpath) / name
                try:
                    out.setdefault(_ino(p), p)
                except OSError:
                    pass
    return out


def plan_facts(video: Path, jobs: Path) -> dict:
    """Topic, style, song and length from the plan.json beside a job's render (or a folder above it)."""
    d = video.parent
    for _ in range(3):
        f = d / "plan.json"
        if f.is_file():
            try:
                plan = json.loads(f.read_text())
            except (OSError, ValueError):
                return {}
            meta, audio = plan.get("meta") or {}, plan.get("audio") or {}
            music = (audio.get("mix") or {}).get("music") or []
            song = audio.get("source_path") or (music[0].get("path") if music else "")
            fps = plan.get("fps") or 30
            try:
                job = str(d.relative_to(jobs.parent.parent))
            except ValueError:
                job = str(d)
            return {"topic": str(meta.get("topic") or ""), "style": str(meta.get("style") or ""),
                    "song": Path(song).stem.replace("_", " ") if song else "",
                    "seconds": (plan.get("duration_frames") or 0) / fps, "job": job}
        if d == jobs or d.parent == d:
            break
        d = d.parent
    return {}


def probe(items: list[Item], cache_file: Path) -> None:
    """Width, height and duration per file (ffprobe), cached by identity (size + mtime)."""
    try:
        cache = json.loads(cache_file.read_text())
    except (OSError, ValueError):
        cache = {}
    fresh = {}
    for it in items:
        key = f"{it.ino[0]}:{it.ino[1]}"
        info = cache.get(key)
        if info is None:
            try:
                out = subprocess.run(
                    ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                     "stream=width,height:format=duration", "-of", "json", str(it.path)],
                    capture_output=True, text=True, timeout=30).stdout
                j = json.loads(out or "{}")
                s = (j.get("streams") or [{}])[0]
                info = {"w": int(s.get("width") or 0), "h": int(s.get("height") or 0),
                        "d": float((j.get("format") or {}).get("duration") or 0)}
            except (OSError, ValueError, subprocess.SubprocessError):
                info = {"w": 0, "h": 0, "d": 0.0}
        fresh[key] = info
        it.width, it.height = info["w"], info["h"]
        it.seconds = info["d"] or it.seconds
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(fresh))


def posters(items: list[Item], out_dir: Path) -> dict[tuple[int, int], str]:
    """A small poster per video (a frame 35% in, past any fade from black), named by identity; stale ones go."""
    out_dir.mkdir(parents=True, exist_ok=True)
    want, made = {}, {}
    for it in items:
        name = f"{it.ino[0]}-{it.ino[1]}.jpg"
        want[name] = it
        made[it.ino] = f"posters/{name}"
    for f in out_dir.glob("*.jpg"):
        if f.name not in want:
            f.unlink(missing_ok=True)
    for name, it in want.items():
        dst = out_dir / name
        if dst.exists():
            continue
        t = max(0.0, (it.seconds or 2.0) * 0.35)
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(it.path), "-frames:v", "1",
                            "-vf", "scale=270:-2", "-q:v", "5", str(dst)], capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            pass
        if not dst.exists():
            made.pop(it.ino, None)
    return made


CSS = """
:root{color-scheme:dark;--bg:#0d0d0f;--card:#17171b;--ink:#ececef;--dim:#9a9aa3;--warn:#e0a458;--acc:#7fb4ff}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,Inter,Helvetica,sans-serif}
header{max-width:1240px;margin:0 auto;padding:28px 24px 4px} h1{margin:0 0 6px;font-size:26px}
header p{margin:0 0 8px;color:var(--dim);max-width:80ch}
nav{max-width:1240px;margin:0 auto;padding:6px 24px 0;display:flex;flex-wrap:wrap;gap:6px;position:sticky;top:0;
  background:var(--bg);z-index:5;padding-bottom:10px}
nav button{font:inherit;font-size:13px;padding:3px 11px;border-radius:999px;border:1px solid #444;background:transparent;
  color:inherit;cursor:pointer} nav button[aria-pressed=true]{background:#2a3a55;border-color:var(--acc)}
main{max-width:1240px;margin:0 auto;padding:0 24px 32px}
h2.day{font-size:15px;color:var(--dim);font-weight:600;margin:22px 0 10px;border-bottom:1px solid #2a2a30;padding-bottom:4px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:18px}
article{background:var(--card);border-radius:10px;overflow:hidden;display:flex;flex-direction:column}
video{width:100%;aspect-ratio:9/16;background:#000;display:block;object-fit:contain}
h3{font-size:14.5px;margin:9px 12px 2px;line-height:1.3;word-break:break-word}
p{margin:3px 12px 6px;font-size:12.5px} .meta{color:var(--dim)} .flaw{color:var(--warn)}
.path{color:#6f6f78;font-size:11px;word-break:break-all} .badge{display:inline-block;font-size:11px;padding:0 7px;
  border-radius:999px;background:#2a3a55;color:#cfe0ff;margin-right:4px} .badge.full{background:#2f4d38;color:#d4f5dd}
a{color:var(--acc)} details{margin-top:28px} summary{cursor:pointer;color:var(--dim)}
"""

FILTER_JS = """
<script>
(() => {
  const nav = document.querySelector('nav');
  if (!nav) return;
  nav.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    nav.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    const g = b.dataset.g;
    document.querySelectorAll('main article').forEach(a => { a.hidden = !!g && a.dataset.g !== g; });
    document.querySelectorAll('main section').forEach(s => {
      s.hidden = ![...s.querySelectorAll('article')].some(a => !a.hidden);
    });
  });
})();
</script>
"""


def _when(t: float) -> str:
    return time.strftime("%m-%d %H:%M", time.localtime(t))


def _card(it: Item, poster: str | None) -> str:
    e = html.escape
    src = "../" + it.rel
    title = it.title or Path(it.rel).stem
    bits = []
    if it.topic:
        bits.append(it.topic[:90])
    if it.song:
        bits.append("song: " + it.song)
    if it.seconds:
        bits.append(f"{it.seconds:.1f} s")
    if it.style:
        bits.append(it.style)
    bits.append(_when(it.mtime))
    bits.append(f"{it.size / 1e6:.1f} MB")
    badges = []
    if it.height:
        full = max(it.width, it.height) >= 1800  # 1080x1920, or a 16:9 story edit at 1920x1080
        badges.append(f'<span class="badge{" full" if full else ""}">{"full res" if full else "preview"} '
                      f'{it.width}x{it.height}</span>')
    if it.site:
        badges.append(f'<span class="badge">{e(it.site)}</span>')
    page = (f' · <a href="../{e(it.page)}">folder page</a>' if it.page else "")
    extra = (f'<p class="meta">{e(it.meta)}</p>' if it.meta else "")
    extra += (f'<p class="meta">{e(it.notes)}</p>' if it.notes else "")
    flaw = (f'<p class="flaw">{e(it.flaw)}</p>' if it.flaw else "")
    also = (" (also " + ", ".join(e(o) for o in it.others[:3]) + ")") if it.others else ""
    job = f"<br>job {e(it.job)}" if it.job else ""
    pa = f' poster="{e(poster)}"' if poster else ""
    if it.width > it.height > 0:  # a 16:9 edit gets a 16:9 player, not a strip inside the 9:16 box
        pa += f' style="aspect-ratio:{it.width}/{it.height}"'
    return (f'<article data-g="{e(it.group)}"><video src="{e(src)}" controls playsinline preload="none"{pa}></video>'
            f'<h3>{e(title)}</h3><p>{"".join(badges)}</p>{extra}<p class="meta">{e(" · ".join(bits))}{page}</p>'
            f'{flaw}<p class="path">{e(it.rel)}{also}{job}</p></article>')


def pending_items(root: Path, *, jobs: Path | None = None, cache: Path | None = None,
                  site_ratings: Path | None = None) -> list[Item]:
    """Every render under `root` not rated on another page or the site, newest first, with its known facts.
    Items rated on this page carry `rated_here`."""
    root = root.resolve()
    base = root.parent
    jobs = jobs or base / "work" / "jobs"
    cache = cache or base / "work" / "cache"
    site_ratings = site_ratings if site_ratings is not None else base / "work" / "feedback" / "site_edits_ratings.json"
    items = collect(root)
    rated, here = rated_elsewhere(root, site_ratings)
    items = [it for it in items if it.ino not in rated]
    notes, jix = folder_notes(root), job_index(jobs)
    site = {}
    for v in _site_lineup().values():
        p = root / v["src"]
        if v["src"] and p.is_file():
            site[_ino(p)] = v["label"]
    for it in items:
        for k, v in notes.get(it.ino, {}).items():
            setattr(it, k, v)
        if it.ino in jix:
            for k, v in plan_facts(jix[it.ino], jobs).items():
                setattr(it, k, v)
        it.site = site.get(it.ino, "")
        it.rated_here = here.get("../" + it.rel)
    probe(items, cache / "pending_probe.json")
    items.sort(key=lambda it: -it.mtime)
    return items


def build(root: Path, *, jobs: Path | None = None, cache: Path | None = None,
          site_ratings: Path | None = None) -> tuple[Path, int, int]:
    """Write <root>/pending/review.html. Returns (page, pending count, rated-here count)."""
    from .reviewpage import add_ratings

    root = root.resolve()
    cache = cache or root.parent / "work" / "cache"
    items = pending_items(root, jobs=jobs, cache=cache, site_ratings=site_ratings)
    page_dir = root / PAGE_DIR
    poster = posters(items, page_dir / "posters")
    todo = [it for it in items if not it.rated_here]
    done = [it for it in items if it.rated_here]

    groups: dict[str, int] = {}
    for it in todo:
        groups[it.group] = groups.get(it.group, 0) + 1
    chips = "".join(f'<button type="button" data-g="{html.escape(g)}" aria-pressed="false">{html.escape(g)} '
                    f'({n})</button>' for g, n in sorted(groups.items(), key=lambda kv: (-kv[1], kv[0])))
    sections, day = [], None
    for it in todo:
        d = time.strftime("%A %d %B", time.localtime(it.mtime))
        if d != day:
            if day is not None:
                sections.append("</div></section>")
            sections.append(f'<section><h2 class="day">{html.escape(d)}</h2><div class="grid">')
            day = d
        sections.append(_card(it, poster.get(it.ino)))
    if day is not None:
        sections.append("</div></section>")
    rated_block = ""
    if done:
        rated_block = (f'<details><summary>Rated here already ({len(done)}): still editable</summary>'
                       f'<div class="grid">{"".join(_card(it, poster.get(it.ino)) for it in done)}</div></details>')
    n_full = sum(1 for it in todo if it.height >= 1800)
    doc = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Pending review: {len(todo)} edits</title><style>{CSS}</style><body>"
        f"<header><h1>Pending review: {len(todo)} edits</h1>"
        f"<p>Every render in output/ that has no rating yet, newest first ({n_full} full res, "
        f"{len(todo) - n_full} previews). Rate each one love / ok / no and add a note: a rated edit leaves this "
        "list next time the page loads. Titles and flaws come from each folder's own review page, songs and topics "
        f"from the job's plan. Rebuilt {time.strftime('%Y-%m-%d %H:%M')}.</p></header>"
        f'<nav><button type="button" data-g="" aria-pressed="true">all ({len(todo)})</button>{chips}</nav>'
        f"<main>{''.join(sections) or '<p>Nothing pending.</p>'}{rated_block}</main>"
        f"{FILTER_JS}</body></html>"
    )
    page_dir.mkdir(parents=True, exist_ok=True)
    page = page_dir / "review.html"
    tmp = page.with_suffix(".tmp")
    tmp.write_text(add_ratings(doc), encoding="utf-8")
    tmp.replace(page)
    return page, len(todo), len(done)

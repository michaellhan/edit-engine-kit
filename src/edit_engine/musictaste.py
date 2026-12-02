"""Music taste page: every edit song we have on disk starting just before its drop (full song available), on one page with
love / ok / no + a note per song, so the user can teach us their taste by ear (they don't know song names).

    .venv/bin/python -m edit_engine.musictaste build           # -> output/music-taste/review.html (cheap)
    .venv/bin/python -m edit_engine.reviewpage serve output/   # http://127.0.0.1:8780/music-taste/review.html
    .venv/bin/python -m edit_engine.musictaste profile         # ratings.json -> work/feedback/music_taste.md
    .venv/bin/python -m edit_engine.musictaste build --only music-taste --out output/music-taste-2  # round 2
    .venv/bin/python -m edit_engine.musictaste pairing         # songs judged per edit type -> output/music-pairing

Each card plays the full song from LEAD_S before its strongest drop (loudness jump; the engine's cached drops
add a bonus); volumes are matched by the loud parts so a louder master doesn't win by volume, shuffled with a fixed seed so
genres are mixed, and shown without view counts so the ratings are the user's ear, not popularity.
"""

from __future__ import annotations

import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .config import get_settings

OUT = Path("output/music-taste")
CLIP_S = 20.0
LEAD_S = 6.0  # seconds of build before the drop
AUDIO_EXTS = {".m4a", ".wav", ".mp3", ".ogg", ".flac", ".webm", ".opus"}
SKIP = re.compile(r"^(ref_|macleod_|brahms_)|_voice|_song$|unused")


def _key(stem: str) -> str:
    return re.sub(r"[^a-z0-9]", "", stem.lower())


def find_songs(root: Path = Path("assets"), only: str | None = None) -> list[Path]:
    """One file per song across assets/*/music (first copy wins; m4a/wav duplicates collapse); `only` = one
    project's music (e.g. "music-taste", the round-2 candidates fetched for this page)."""
    seen: dict[str, Path] = {}
    for p in sorted(root.glob(f"{only or '*'}/music/*")):
        if p.suffix.lower() not in AUDIO_EXTS or SKIP.search(p.stem) or p.parent.parent.name == "real":
            continue
        if only is None and p.parent.parent.name == "music-taste":  # round-2 candidates have their own page
            continue
        seen.setdefault(_key(p.stem), p)
    return list(seen.values())


def _clean(t: str, p: Path) -> str:
    """'youtube ID (Artist - Song, 153M views)' / 'soundcloud track N' / a URL -> a readable label."""
    m = re.match(r"^(?:youtube \S+|soundcloud track \d+)\s*\((.*)\)\s*$", t)
    if m:
        t = m.group(1)
    elif re.match(r"^(soundcloud track \d+|https?://|youtube \S+)", t):
        return p.stem.replace("_", " ")
    t = re.sub(r",\s*\d+(\.\d+)?[KMB] views", "", t)
    t = re.sub(r",?\s*(official [^,)]*upload|via ref-music[^)]*)", "", t, flags=re.I)
    t = re.sub(r"\s*[(\[](official[^)\]]*|\d{4} remaster)[)\]]", "", t, flags=re.I)
    return t.strip(" ,-") or p.stem.replace("_", " ")


def title_of(p: Path) -> str:
    return _clean(_raw_title(p), p)


def _raw_title(p: Path) -> str:
    src = p.with_suffix(".src.txt")
    if src.exists():
        t = src.read_text().split("|")[0].strip()
        if t:
            return t
    for info in (p.with_suffix(".info.json"), p.with_suffix(".m4a").with_suffix(".info.json")):
        if info.exists():
            try:
                t = json.loads(info.read_text()).get("title")
                if t:
                    return t
            except ValueError:
                pass
    return p.stem.replace("_", " ")


def _cached_analysis(p: Path, cache: Path):
    from .pipeline import AUDIO_CACHE_VERSION, _cache_key, analyze_music

    if (cache / f"audio-{p.stem}-{_cache_key(p, f'audio{AUDIO_CACHE_VERSION}')}.json").exists():
        return analyze_music(p, cache)
    return None


HOP = 0.25  # loudness frame, seconds
PLAYABLE = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le", "pcm_s24le", "pcm_f32le"}


def loudness(p: Path):
    """(per-frame RMS dB at HOP spacing, duration) from a cheap 8 kHz mono decode (no beat tracking)."""
    import numpy as np

    sr = 8000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le",
                          "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    hop = int(sr * HOP)
    n = len(x) // hop
    rms = np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-9)
    return 20 * np.log10(rms), len(x) / sr


def find_drops(db, engine_drops: list[float], k: int = 3) -> list[float]:
    """Up to k drop times, strongest first. A drop = the music jumping up into the track's loud level: score is
    the 4 s mean loudness after minus the 4 s before; the engine's own detected drops get a small bonus. Anything
    in the first 8 s is ignored when a later drop exists (a song starting is not a drop)."""
    import numpy as np

    w = int(4 / HOP)
    n = len(db)
    if n < 3 * w:
        return [0.0]
    c = np.concatenate([[0.0], np.cumsum(db)])
    idx = np.arange(w, n - w)
    before = (c[idx] - c[idx - w]) / w
    after = (c[idx + w] - c[idx]) / w
    rise = after - before
    loud = np.percentile(after, 80)
    cands: dict[int, float] = {}
    for j, i in enumerate(idx):
        lo, hi = max(0, j - 2 * w), min(len(idx), j + 2 * w + 1)
        if rise[j] >= 2.5 and after[j] >= loud - 3 and rise[j] == rise[lo:hi].max():
            cands[int(i)] = float(rise[j])
    for d in engine_drops:
        i = int(round(d / HOP))
        if w <= i < n - w:
            j = i - w
            cands[i] = max(cands.get(i, -9.0), float(rise[j]) + 1.5)
    # edits use the first big drop: a later one must be clearly bigger (1.5 dB per minute into the song)
    ranked = sorted(cands, key=lambda i: -(cands[i] - 1.5 * i * HOP / 60))
    # a song starting is not a drop: ignore the first 8 s (15 s in songs over 2 minutes, e.g. Billie Jean's intro)
    floor = 15.0 if n * HOP > 120 else 8.0
    late = [i for i in ranked if i * HOP >= floor]
    ranked = late or ranked
    out: list[float] = []
    for i in ranked:
        t = round(i * HOP, 2)
        if all(abs(t - o) >= 10 for o in out):
            out.append(t)
        if len(out) == k:
            break
    if not out or out[0] < floor:  # no jump after the intro: start where the loudest 4 s begins
        out = [round(float(idx[int(np.argmax(after))]) * HOP, 2)] + [t for t in out if t >= floor][: k - 1]
    return out


def song_info(p: Path, cache: Path) -> dict:
    """Drops (strongest first), default start (LEAD_S before the best drop), bpm, duration, playback volume."""
    import numpy as np

    db, dur = loudness(p)
    a = _cached_analysis(p, cache)
    drops = find_drops(db, list((a.structure or {}).get("drops") or []) if a else [])
    # loudness match by the loud parts: louder masters are turned down (a <video> can't go above 1.0)
    vol = float(min(1.0, 10 ** ((-14.0 - float(np.percentile(db, 90))) / 20)))
    return {"drops": drops, "start": round(max(0.0, drops[0] - LEAD_S), 2), "bpm": round(a.tempo, 1) if a else 0.0,
            "dur": round(dur, 2), "vol": round(vol, 3)}


def link_song(p: Path) -> str:
    """The full song next to the page (a symlink; the review server follows it and serves byte ranges)."""
    d = OUT / "songs"
    d.mkdir(parents=True, exist_ok=True)
    codec = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip()
    if codec not in PLAYABLE:  # e.g. E-AC-3 in an .m4a: browsers can't decode it, so serve an AAC copy
        out = d / f"{_key(p.stem)}.aac.m4a"
        if not out.exists() or out.stat().st_mtime < p.stat().st_mtime:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-vn", "-c:a", "aac", "-b:a", "192k",
                            "-movflags", "+faststart", str(out)], check=True)
        return f"songs/{out.name}"
    link = d / f"{_key(p.stem)}{p.suffix.lower()}"
    if link.is_symlink() or link.exists():
        link.unlink()
    try:
        link.symlink_to(p.resolve())
    except OSError:  # Windows without Developer Mode can't make symlinks: a hard link, else a copy
        try:
            os.link(p.resolve(), link)
        except OSError:
            shutil.copy2(p, link)
    return f"songs/{link.name}"


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Music taste</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{{margin:0;background:#111;color:#eee;font:15px/1.45 -apple-system,BlinkMacSystemFont,sans-serif}}
header{{max-width:880px;margin:0 auto;padding:24px 20px 8px}}
h1{{font-size:22px;margin:0 0 6px}} header p{{margin:4px 0;color:#bbb}}
header label{{color:#ddd;cursor:pointer}}
main{{max-width:880px;margin:0 auto;padding:8px 20px 40px;display:grid;gap:12px}}
article{{background:#1c1c1c;border:1px solid #2c2c2c;border-radius:10px;padding:12px 4px 2px}}
article.playing{{border-color:#1db954}}
article h3{{margin:0 12px 2px;font-size:15px;font-weight:600}}
article .meta{{margin:0 12px 6px;color:#999;font-size:12.5px}}
article video{{display:none}} .n{{color:#777;margin-right:6px}}
.player{{display:flex;align-items:center;gap:12px;margin:4px 12px 4px}}
.play{{flex:none;width:64px;height:64px;border-radius:50%;border:0;background:#1db954;color:#000;font-size:26px;
cursor:pointer;line-height:64px;padding:0}} .play.on{{background:#fff}}
.track{{flex:1;height:14px;background:#333;border-radius:7px;cursor:pointer;position:relative}}
.fill{{position:absolute;left:0;top:0;bottom:0;width:0;background:#1db954;border-radius:7px;pointer-events:none}}
.dm{{position:absolute;top:-5px;bottom:-5px;width:3px;margin-left:-1px;background:#e33;pointer-events:none}}
.dm.alt{{background:#e3333388}}
.time{{flex:none;width:88px;color:#999;font-size:12.5px;text-align:right}}
.jumps{{margin:0 12px 6px 88px;display:flex;gap:6px;flex-wrap:wrap}}
.jumps button{{background:#2a2a2a;color:#ddd;border:1px solid #3a3a3a;border-radius:6px;padding:3px 9px;
font-size:12.5px;cursor:pointer}}
</style></head><body>
<header><h1>{heading}: {n} songs</h1>
<p>Tap the green <b>▶</b>. Each song starts a few seconds before its drop (the red line). The whole song is
there, so tap anywhere on the bar, or use <b>from start</b> / <b>drop 2</b>, to hear more. Volumes are matched.</p>
<p>Then press <b>love</b>, <b>ok</b> or <b>no</b>. Add a note if anything stands out, e.g. "drop too soft",
"love the vocals", "too slow", "overused", "perfect for anime". Every click is saved, and Claude reads them.</p>
<p><label><input type="checkbox" id="auto" checked> Go to the next song after {clip:.0f} s</label>
(it stays on a song once you tap its bar or a jump button)</p></header>
<main>
{cards}
</main>
<script>
const au=new Audio(); au.preload='auto';
const auto=document.getElementById('auto');
const cards=[...document.querySelectorAll('article')];
let cur=null, stopAt=null;
const fmt=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
function ui(){{cards.forEach(a=>{{const on=a===cur, b=a.querySelector('.play');
  b.textContent=on&&!au.paused?'❚❚':'▶'; b.classList.toggle('on',on&&!au.paused); a.classList.toggle('playing',on);}});}}
function go(a,t,keep){{
  const d=a.dataset;
  if(cur!==a){{
    if(cur) cur.querySelector('.fill').style.width='0';
    cur=a; au.src=d.song; au.volume=+d.vol;
  }}
  stopAt=keep?null:t+{clip};
  const seek=()=>{{au.currentTime=t; au.play();}};
  if(au.readyState>=1) seek(); else au.addEventListener('loadedmetadata',seek,{{once:true}});
}}
cards.forEach((a,i)=>{{
  const d=a.dataset, tr=a.querySelector('.track');
  a.querySelector('.play').onclick=()=>{{ if(cur===a){{ au.paused?au.play():au.pause(); }} else go(a,+d.start,false); }};
  tr.onclick=e=>{{const r=tr.getBoundingClientRect(); go(a,(e.clientX-r.left)/r.width*(+d.dur),true);}};
  a.querySelectorAll('.jumps button').forEach(b=>b.onclick=()=>go(a,+b.dataset.t,true));
}});
au.addEventListener('play',ui); au.addEventListener('pause',ui);
au.addEventListener('timeupdate',()=>{{ if(!cur) return; const d=+cur.dataset.dur||au.duration;
  cur.querySelector('.fill').style.width=(au.currentTime/d*100)+'%';
  cur.querySelector('.time').textContent=fmt(au.currentTime)+' / '+fmt(d);
  if(stopAt!==null && au.currentTime>=stopAt){{ stopAt=null; next(); }} }});
au.addEventListener('ended',next);
function next(){{ const i=cards.indexOf(cur); const n=cards[i+1];
  if(auto.checked && n){{ n.scrollIntoView({{behavior:'smooth',block:'center'}}); go(n,+n.dataset.start,false); }}
  else au.pause(); }}
</script></body></html>"""


def _meta(r: dict) -> str:
    bpm = f"{r['bpm']:.0f} BPM · " if r["bpm"] else ""
    return f"{bpm}{len(r['drops'])} drop{'s' if len(r['drops']) > 1 else ''} found · full song"


def _card(i: int, r: dict) -> str:
    dur = max(r["dur"], 1.0)
    marks = "".join(f'<div class="dm{" alt" if k else ""}" style="left:{t / dur * 100:.2f}%"></div>'
                    for k, t in enumerate(r["drops"]))
    fmt = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"  # noqa: E731
    jumps = '<button data-t="0">from start</button>' + "".join(
        f'<button data-t="{max(0.0, t - LEAD_S):.2f}">{"drop" if k == 0 else f"drop {k + 1}"} {fmt(t)}</button>'
        for k, t in enumerate(r["drops"]))
    return (f'<article data-song="{r["song"]}" data-start="{r["start"]}" data-dur="{r["dur"]}" data-vol="{r["vol"]}">'
            f'<h3><span class="n">{i}.</span>{html.escape(r["title"])}</h3><p class="meta">{_meta(r)}</p>'
            f'<div class="player"><button class="play" aria-label="play">▶</button><div class="track">'
            f'<div class="fill"></div>{marks}</div><span class="time">{fmt(r["start"])} / {fmt(dur)}</span></div>'
            f'<div class="jumps">{jumps}</div>'
            # the hidden <video> is only the ratings bar's anchor: its src is the rating key (kept from the first
            # version of this page, so earlier ratings still line up)
            f'<video preload="none" src="clips/{_key(Path(r["file"]).stem)}.m4a"></video></article>')


def build(seed: int = 7, only: str | None = None, out: Path | None = None) -> Path:
    global OUT
    OUT = out or OUT
    cache = get_settings().work_dir / "cache"
    rows = []
    for p in find_songs(only=only):
        try:
            info = song_info(p, cache)
            rows.append({"file": str(p), "song": link_song(p), "title": title_of(p), **info})
        except Exception as exc:  # noqa: BLE001 - one unreadable track must not sink the page
            print(f"skip {p}: {exc}", file=sys.stderr)
            continue
        print(f"{len(rows):3d} {p.parent.parent.name}/{p.name}  drops {info['drops']}  vol {info['vol']}", flush=True)
    random.Random(seed).shuffle(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "songs.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    from .reviewpage import add_ratings

    page = OUT / "review.html"
    page.write_text(add_ratings(PAGE.format(n=len(rows), clip=CLIP_S + 5, heading="Music taste" + (" round 2" if only else ""),
                                            cards="\n".join(_card(i, r) for i, r in enumerate(rows, 1)))))
    return page


def profile(out: Path | None = None) -> Path:
    """The user's ratings joined with the songs -> work/feedback/music_taste.md (loved / ok / no + notes)."""
    global OUT
    OUT = out or OUT
    rows = {f"clips/{_key(Path(r['file']).stem)}.m4a": r for r in json.loads((OUT / "songs.json").read_text())}
    rf = OUT / "ratings.json"
    data = json.loads(rf.read_text()) if rf.exists() else {}
    ratings = data.get("ratings", data)
    groups: dict[str, list[str]] = {"love": [], "ok": [], "no": [], "": []}
    for clip, r in rows.items():
        d = ratings.get(clip, {})
        line = f"- {r['title']} ({r['bpm']:.0f} BPM; {r['file']})" + (f": \"{d['note']}\"" if d.get("note") else "")
        groups.setdefault(d.get("r", ""), []).append(line)
    out = get_settings().work_dir / "feedback" / f"{OUT.name.replace('-', '_')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# The user's music ratings ({OUT})\n\n" + "\n\n".join(
        f"## {k or 'not rated'} ({len(v)})\n" + "\n".join(v) for k, v in groups.items() if v) + "\n")
    return out


# --- pairing round: songs judged per edit type -------------------------------------------------------------

PAIR_OUT = Path("output/music-pairing")
PAIR_PER_TYPE = 4  # catalog's best fits per edit type, plus one wildcard from a lane it doesn't pair with
# a muted loop that shows what each edit type looks like: (file, start s); 16:9 sources are centre-cropped to 9:16
PAIR_VISUALS = {
    "rage": ("output/unreviewed/anime/thorfinn-slit-your-throat-rage-stutter.mp4", 6.0),
    "hype": ("output/velocity/caleb-detroit-nonstop-beat-cuts.mp4", 0.0),
    "aura": ("output/alpoge/alpoge-rage-orbital-face-stutter.mp4", 3.0),
    "sad": ("assets/lee-kuan-yew/footage/archive_cna_separation-from-malaysia-1965.mp4", None),
    "nostalgic": ("output/interview_drop/gukesh-champion-boy-in-the-photo.mp4", 0.0),
    "epic": ("assets/napoleon/footage/film_sony_austerlitz-ice-battle.mp4", None),
    "ironic": ("output/palantir/palantir-dominance-16s.mp4", 0.0),
    "glamour": ("output/unreviewed/bond-craig-silva-resurrection-drop-preview.mp4", 4.0),
    "triumph": ("output/aura/caleb-detroit-routine-podium-to-comeback.mp4", 0.0),
    "storyline": ("output/unreviewed/wemby-luka-cup-spurs-comeback-storyline-preview.mp4", 0.0),
    "dance": ("output/archive/corpus-eval-2026-11-27/dance_mashup.mp4", 0.0),
    "speed": ("assets/isle-of-man-tt/footage/onboard_tt-races_hickman-fastest-lap-136mph.mp4", None),
    "eerie": ("output/velocity/palantir-military-hardware-no-talking.mp4", 0.0),
}


def _duration(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def pair_visual(edit_type: str, out_dir: Path) -> str | None:
    """A 20 s muted 9:16 loop (540x960) of an edit of this type; None when the source is missing."""
    src, start = PAIR_VISUALS.get(edit_type, (None, None))
    if not src or not Path(src).exists():
        return None
    out = out_dir / "visuals" / f"{edit_type}.mp4"
    if not out.exists() or out.stat().st_mtime < Path(src).stat().st_mtime:
        out.parent.mkdir(parents=True, exist_ok=True)
        dur = _duration(Path(src))
        ss = start if start is not None else max(0.0, dur * 0.3)
        det = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{ss}", "-t", "6", "-i", src, "-an",
                              "-vf", "cropdetect=limit=24:round=2", "-f", "null", "-"],
                             capture_output=True, text=True).stderr
        bars = re.findall(r"crop=(\d+:\d+:\d+:\d+)", det)  # baked-in letterbox bars -> cut them off first
        vf = ((f"crop={bars[-1]}," if bars else "")
              + "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',scale=540:960:force_original_aspect_ratio=increase,"
              "crop=540:960,fps=30")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss}", "-t", "20", "-i", src, "-an", "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(out)], check=True)
    return f"visuals/{out.name}"


def pair_picks(per_type: int = PAIR_PER_TYPE, max_types_per_song: int = 3) -> dict[str, list[tuple[dict, bool]]]:
    """Edit type -> [(song, wildcard?)]: the catalog's best on-disk fits (at most 2 per lane, a song in at most
    `max_types_per_song` types), then one wildcard: the best mood match from a lane the type doesn't list."""
    from . import musiccatalog as mc

    used: dict[str, int] = {}
    out: dict[str, list[tuple[dict, bool]]] = {}
    for tid, et in mc.edit_types().items():
        picks, lanes = [], {}
        ranked = [p.song for p in mc.suggest(edit_type=tid, n=60)]
        # one slot goes to the best fit the user said no to (or never heard) ALONE: does it work in its edit?
        retry = next((s for s in ranked if s.get("rating", "") in ("no", "")
                      and used.get(s["stem"], 0) < max_types_per_song), None)
        for s in ranked:
            if len(picks) == per_type - (retry is not None):
                break
            if s is retry or used.get(s["stem"], 0) >= max_types_per_song or lanes.get(s["lane"], 0) >= 2:
                continue
            picks.append((s, False))
            lanes[s["lane"]] = lanes.get(s["lane"], 0) + 1
            used[s["stem"]] = used.get(s["stem"], 0) + 1
        if retry:
            picks.append((retry, False))
            used[retry["stem"]] = used.get(retry["stem"], 0) + 1
        taken = {s["stem"] for s, _ in picks}
        wild = [s for s in mc.songs() if s["lane"] not in et["lanes"] and tid not in s["fits"]
                and s["stem"] not in taken and used.get(s["stem"], 0) < max_types_per_song and mc.find_file(s["stem"])]
        wild.sort(key=lambda s: (-len(set(s["moods"]) & set(et["moods"])),
                                 -mc.RATING_WEIGHT.get(s.get("rating", ""), 0.6), s["stem"]))
        if wild:
            picks.append((wild[0], True))
            used[wild[0]["stem"]] = used.get(wild[0]["stem"], 0) + 1
        out[tid] = picks
    return out


PAIR_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Music x edit type</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{{margin:0;background:#111;color:#eee;font:15px/1.45 -apple-system,BlinkMacSystemFont,sans-serif}}
header{{max-width:980px;margin:0 auto;padding:24px 20px 8px}} h1{{font-size:22px;margin:0 0 6px}}
header p{{margin:4px 0;color:#bbb}}
main{{max-width:980px;margin:0 auto;padding:8px 20px 60px;display:grid;gap:22px}}
section{{background:#191919;border:1px solid #2c2c2c;border-radius:12px;padding:14px;display:flex;gap:16px}}
.vis{{flex:none;width:150px}} .vis video{{width:150px;height:267px;border-radius:8px;background:#000;object-fit:cover}}
.vis .none{{width:150px;height:267px;border-radius:8px;background:#222;color:#666;display:flex;align-items:center;
justify-content:center;text-align:center;font-size:12px;padding:8px;box-sizing:border-box}}
.body{{flex:1;min-width:0}} h2{{margin:0;font-size:18px}} .about{{color:#aaa;margin:2px 0 10px;font-size:13.5px}}
.song{{border-top:1px solid #2a2a2a;padding:8px 0}} .song.playing .title{{color:#1db954}}
.row{{display:flex;align-items:center;gap:10px}}
.play{{flex:none;width:44px;height:44px;border-radius:50%;border:0;background:#1db954;color:#000;font-size:17px;cursor:pointer}}
.play.on{{background:#fff}}
.title{{flex:1;min-width:0;font-weight:600;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.title small{{color:#888;font-weight:400}}
.track{{height:8px;background:#333;border-radius:4px;cursor:pointer;position:relative;margin:6px 0 6px 54px}}
.fill{{position:absolute;left:0;top:0;bottom:0;width:0;background:#1db954;border-radius:4px;pointer-events:none}}
.rate{{display:flex;gap:6px;margin-left:54px;flex-wrap:wrap;align-items:center}}
.rate button{{background:#262626;color:#ddd;border:1px solid #3a3a3a;border-radius:6px;padding:4px 12px;cursor:pointer;font-size:13px}}
.rate button.on[data-r=fits]{{background:#1db954;color:#000;border-color:#1db954}}
.rate button.on[data-r=maybe]{{background:#d9a400;color:#000;border-color:#d9a400}}
.rate button.on[data-r=no]{{background:#c33;color:#fff;border-color:#c33}}
.rate input{{flex:1;min-width:160px;background:#1d1d1d;border:1px solid #333;border-radius:6px;color:#ddd;padding:4px 8px;font-size:13px}}
#bar{{position:fixed;right:14px;bottom:14px;background:#222;border:1px solid #444;border-radius:8px;padding:6px 12px;font-size:13px;color:#ccc}}
@media (max-width:640px){{section{{flex-direction:column}} .vis,.vis video,.vis .none{{width:120px;height:213px}}}}
</style></head><body>
<header><h1>Does this song fit this kind of edit?</h1>
<p>{n_types} kinds of edit, {n} songs. Each section shows what that edit type looks like (a muted loop, not cut to the
song) next to songs for it. Tap <b>▶</b>: the song starts near its drop and the loop plays beside it. Then rate the
<b>pairing</b>, not the song: <b>fits</b> / <b>maybe</b> / <b>doesn't fit</b>. Add a note when you know why
("too happy for this", "perfect for a villain").</p>
<p>The last song in each section is a wildcard from a genre the system doesn't pair with that edit type yet, so
tell it when the wildcard works. Every click saves, and suggestions learn from your ratings.</p></header>
<main>
{sections}
</main>
<div id="bar">0 rated</div>
<script>
const au=new Audio(); let cur=null;
const data={{}};
const fmt=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
const songs=[...document.querySelectorAll('.song')];
function vis(el){{return el.closest('section').querySelector('.vis video');}}
function ui(){{songs.forEach(s=>{{const on=s===cur; const b=s.querySelector('.play');
  b.textContent=on&&!au.paused?'❚❚':'▶'; b.classList.toggle('on',on&&!au.paused); s.classList.toggle('playing',on);}});
  document.querySelectorAll('.vis video').forEach(v=>{{const on=cur&&vis(cur)===v&&!au.paused; if(on){{v.play().catch(()=>{{}});}} else v.pause();}});}}
function go(s,t){{ if(cur!==s){{ if(cur) cur.querySelector('.fill').style.width='0'; cur=s; au.src=s.dataset.song; au.volume=+s.dataset.vol;
    const v=vis(s); if(v) v.currentTime=0; }}
  const seek=()=>{{au.currentTime=t; au.play();}};
  if(au.readyState>=1) seek(); else au.addEventListener('loadedmetadata',seek,{{once:true}}); }}
songs.forEach(s=>{{
  s.querySelector('.play').onclick=()=>{{ if(cur===s){{au.paused?au.play():au.pause();}} else go(s,+s.dataset.start); }};
  const tr=s.querySelector('.track'); tr.onclick=e=>{{const r=tr.getBoundingClientRect(); go(s,(e.clientX-r.left)/r.width*(+s.dataset.dur));}};
  const k=s.dataset.key;
  s.querySelectorAll('.rate button').forEach(b=>b.onclick=()=>{{const d=data[k]=data[k]||{{}};
    d.r = d.r===b.dataset.r ? '' : b.dataset.r; d.t=new Date().toISOString(); paint(s); save();}});
  const inp=s.querySelector('.rate input'); inp.oninput=()=>{{const d=data[k]=data[k]||{{}}; d.note=inp.value; d.t=new Date().toISOString(); save();}};
}});
function paint(s){{const d=data[s.dataset.key]||{{}}; s.querySelectorAll('.rate button').forEach(b=>b.classList.toggle('on',b.dataset.r===d.r));
  s.querySelector('.rate input').value=d.note||''; }}
let timer=null, onDisk=false;
function count(){{const k=songs.filter(s=>(data[s.dataset.key]||{{}}).r).length;
  document.getElementById('bar').textContent=k+'/'+songs.length+' rated · '+(onDisk?'saved to disk':'saved in this browser');}}
function save(){{localStorage.setItem('pairing',JSON.stringify(data)); count(); clearTimeout(timer);
  timer=setTimeout(()=>fetch('ratings',{{method:'POST',headers:{{'Content-Type':'application/json'}},
    body:JSON.stringify({{folder:'music-pairing',ratings:data}})}}).then(r=>{{onDisk=r.ok; count();}}).catch(()=>{{}}),400);}}
au.addEventListener('play',ui); au.addEventListener('pause',ui);
au.addEventListener('timeupdate',()=>{{ if(!cur) return; const d=+cur.dataset.dur||au.duration;
  cur.querySelector('.fill').style.width=(au.currentTime/d*100)+'%'; }});
au.addEventListener('ended',ui);
Object.assign(data, JSON.parse(localStorage.getItem('pairing')||'{{}}'));
fetch('ratings.json',{{cache:'no-store'}}).then(r=>r.ok?r.json():{{}}).then(disk=>{{
  for(const [k,d] of Object.entries(disk.ratings||{{}})) if(!data[k]||(d.t||'')>(data[k].t||'')) data[k]=d;
  onDisk=!!disk.ratings; songs.forEach(paint); count(); }}).catch(()=>{{songs.forEach(paint); count();}});
</script></body></html>"""


def build_pairing(out: Path = PAIR_OUT) -> Path:
    """output/music-pairing/review.html: for each edit type, a muted loop of that kind of edit and 5 songs to rate
    as a PAIRING (fits / maybe / doesn't fit). Ratings -> ratings.json, keyed '<type>/<stem>';
    `musiccatalog refresh` folds them into the catalog, where they outrank the songs-alone ratings."""
    global OUT
    from . import musiccatalog as mc

    OUT = out
    cache = get_settings().work_dir / "cache"
    info: dict[str, dict] = {}
    sections, n = [], 0
    all_picks = pair_picks()
    for tid, picks in all_picks.items():
        et = mc.edit_types()[tid]
        v = pair_visual(tid, out)
        vis = (f'<video src="{v}" muted loop playsinline preload="metadata"></video>' if v
               else f'<div class="none">{html.escape(et["label"])}</div>')
        rows = []
        for s, wild in picks:
            f = mc.find_file(s["stem"])
            if s["stem"] not in info:
                info[s["stem"]] = {**song_info(f, cache), "song": link_song(f)}
            i = info[s["stem"]]
            who = f' <small>{html.escape(s["artist"])}</small>' if s.get("artist") else ""
            rows.append(f'<div class="song" data-key="{tid}/{s["stem"]}" data-song="{i["song"]}" data-start="{i["start"]}" '
                        f'data-dur="{i["dur"]}" data-vol="{i["vol"]}"><div class="row"><button class="play">▶</button>'
                        f'<div class="title">{html.escape(s["title"])}{who}{" <small>· wildcard</small>" if wild else ""}'
                        f'</div></div><div class="track"><div class="fill"></div></div><div class="rate">'
                        f'<button data-r="fits">fits</button><button data-r="maybe">maybe</button>'
                        f'<button data-r="no">doesn\'t fit</button><input placeholder="note (optional)"></div></div>')
            n += 1
        sections.append(f'<section id="{tid}"><div class="vis">{vis}</div><div class="body">'
                        f'<h2>{html.escape(et["label"][0].upper() + et["label"][1:])}</h2>'
                        f'<p class="about">{html.escape(et["about"])}</p>{"".join(rows)}</div></section>')
        print(f"{tid:10s} {', '.join(s['stem'] + ('*' if w else '') for s, w in picks)}", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    page = out / "review.html"
    page.write_text(PAIR_PAGE.format(n_types=len(sections), n=n, sections="\n".join(sections)))
    (out / "picks.json").write_text(json.dumps({t: [s["stem"] for s, _ in p] for t, p in all_picks.items()},
                                               indent=1))
    return page


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(prog="python -m edit_engine.musictaste")
    ap.add_argument("cmd", nargs="?", default="build", choices=["build", "profile", "pairing"])
    ap.add_argument("--only", help="one project's music, e.g. music-taste (the round-2 candidates)")
    ap.add_argument("--out", type=Path, help="page folder (default output/music-taste)")
    a = ap.parse_args()
    if a.cmd == "pairing":
        print(build_pairing(a.out or PAIR_OUT))
    else:
        print(build(only=a.only, out=a.out) if a.cmd == "build" else profile(out=a.out))


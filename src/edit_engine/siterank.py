"""Ranks the edits on michael-han.com/edits (the user, 2026-11-29: "rank the best by a combo of my feedback (weighed
50%) how positive/negative it is and then your ai reviewer's feedback from the engine").

score = YOU_WEIGHT x the user's part + (1 - YOU_WEIGHT) x the AI reviewer's part, both 0..1:
- the user's part: their verdict (love / ok / no, VERDICT_BASE) moved by how positive or negative their note is
  (mood -1..1, MOOD_SWAY). A note with no verdict counts from the middle.
- the AI reviewer's part: Gemini watches the edit on its own (judge.watch_notes, the judge's dimensions scored
  1-10, the user's standing rules in its prompt) and the mean score maps 1..10 -> 0..1.

`sitegallery rank` (also the end of `build` and `new`) reviews any edit whose web copy changed, rates the mood of
new notes in one batched call, and writes `ai` and `mood` into edits.json and new.json. The page (edits.js
`score()`, same constants) combines them live, so a fresh verdict re-ranks at once; a note edited since the last
run is read with a small word list until the next run. Reviews and moods are kept in work/feedback/site_ai.json.
"""

from __future__ import annotations

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel, Field

YOU_WEIGHT = 0.5
VERDICT_BASE = {"love": 0.85, "ok": 0.5, "no": 0.15}
MOOD_SWAY = 0.15
REVIEW_WORKERS = 4  # network-bound Gemini calls; the 720p top-10 copies are scaled to 540x960 first (ffmpeg)


def note_hash(note: str) -> str:
    """FNV-1a (32 bit) over the note's code points; edits.js noteHash() is the same, so the page can tell whether
    the mood in the manifest belongs to the note it has."""
    h = 0x811C9DC5
    for ch in note.strip():
        h = ((h ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


# Fallback mood (no Gemini, or a note edited after the last run). edits.js lexMood() mirrors it.
_GOOD = ("love", "loved", "great", "good", "solid", "fine", "nice", "cool", "like", "likes", "perfect", "fire",
         "amazing", "best", "works", "fits", "clean", "strong", "awesome", "banger")
_BAD = ("sucks", "awful", "atrocious", "unwatchable", "terrible", "horrible", "bad", "weird", "boring", "wrong",
        "strange", "abrupt", "cringe", "hate", "worse", "worst", "overzoomed", "muffled", "random", "no go",
        "doesnt fit", "doesn't fit", "dont like", "don't like", "not fit", "cut off", "cuts off", "too")
_ASK = ("need", "needs", "should", "could", "fix", "better", "more", "less", "earlier", "later", "why")


def lex_mood(note: str) -> float:
    t = " " + re.sub(r"[^a-z' ]+", " ", note.lower().replace("’", "'")) + " "
    count = lambda words: sum(t.count(f" {w} ") for w in words)  # noqa: E731
    good, bad, ask = count(_GOOD), count(_BAD), count(_ASK)
    neg = sum(t.count(f" {w} ") for w in ("not", "dont", "don't", "isnt", "no"))  # "not good" is not praise
    raw = (good - min(good, neg)) - 1.5 * bad - 0.35 * ask
    return max(-1.0, min(1.0, raw / 4.0))


class Mood(BaseModel):
    id: str
    mood: float = Field(description="-1 (scathing: unwatchable, a no go) .. 0 (mixed) .. 1 (glowing, nothing to fix)")


class Moods(BaseModel):
    items: list[Mood]


MOOD_PROMPT = """The person who reviews these short-form video edits wrote one note per edit after watching it,
alongside a verdict (love / ok / no). For each note, how positive or negative is it about the edit as it stands?
-1 = scathing (unwatchable, a no go), -0.5 = mostly problems, 0 = mixed, 0.5 = good with small fixes, 1 = glowing.
A list of fixes is mildly negative unless it says the rest is good ("rest is fine", "pretty solid", "music is
good" lean positive). Judge the note's words, not the verdict. Return one item per id.

{notes}"""


def score(rating: dict | None, ai: dict | None, mood: float | None = None) -> float | None:
    """0..1 combined score, or None with neither part (same rule as edits.js score())."""
    you = None
    if rating and (rating.get("r") or (rating.get("note") or "").strip()):
        note = (rating.get("note") or "").strip()
        m = (mood if mood is not None else lex_mood(note)) if note else 0.0
        you = min(1.0, max(0.0, VERDICT_BASE.get(rating.get("r") or "", 0.5) + MOOD_SWAY * m))
    a = (ai["score"] - 1) / 9 if ai and ai.get("score") else None
    if you is None or a is None:
        return you if a is None else a
    return YOU_WEIGHT * you + (1 - YOU_WEIGHT) * a


def _store_path() -> Path:
    from .sitegallery import RATINGS

    return RATINGS.with_name("site_ai.json")


def load_store(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or _store_path()).read_text())
    except (OSError, ValueError):
        data = {}
    data.setdefault("reviews", {})
    data.setdefault("moods", {})
    return data


def _video_of(entry: dict, gallery: Path) -> tuple[Path, str]:
    """The web copy the page plays, and its fingerprint (the ?query on its URL)."""
    rel, _, fp = entry["video"].partition("?")
    return gallery / rel, fp


def video_size(video: Path) -> tuple[int, int] | None:
    from .media import probe_video

    try:
        info = probe_video(video)
    except Exception:  # noqa: BLE001
        return None
    return info.width, info.height


def landscape_view(video: Path) -> Path:
    """The 16:9 picture of a true landscape edit's web copy, which the page letterboxes into 9:16, centred (sitegallery
    new_encoding): the reviewer watches the edit as it was made, not the page's black bars. The exact centred 16:9
    crop, since detect_band's 64-row band can miss a few rows of picture. Cached in work/cache/judge."""
    import hashlib
    import subprocess

    from .config import get_settings

    st = video.stat()
    key = hashlib.sha1(f"{video.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
    out = get_settings().work_dir / "cache" / "judge" / f"{video.stem[:40]}-{key}-land.mp4"
    if out.exists() and out.stat().st_size > 0:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.mp4")
    vf = "crop=w=iw:h=trunc(iw*9/32)*2:x=0:y=trunc((ih-trunc(iw*9/32)*2)/4)*2,setsar=1"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "2", "-c:a", "copy", str(tmp)],
                   check=True, capture_output=True, timeout=300)
    tmp.replace(out)
    return out


def review(client, entry: dict, video: Path) -> dict:
    from .ai.judge import watch_notes

    topic = entry["title"] + (f" ({entry['blurb']})" if entry.get("blurb") else "")
    view = {}
    if entry.get("landscape"):  # a true 16:9 edit the user asked for (2026-11-29), not a band inside a vertical one
        view = {"view": "land"}
        probe = video_size(video)
        if probe and probe[0] < probe[1]:  # the page's letterboxed copy
            video = landscape_view(video)
        topic += " [a 16:9 landscape edit, made to be watched in landscape full screen]"
    n = watch_notes(client, video, topic)
    dims = {s.dimension: max(1, min(10, int(s.score))) for s in n.scores}
    mean = sum(dims.values()) / len(dims) if dims else 0.0
    probs = [f"{int(p.at_s // 60)}:{int(p.at_s % 60):02d} {p.what}" for p in n.problems[:3]]
    return {"score": round(mean, 1), "dims": dims, "summary": n.summary, "problems": probs,
            "model": client.model_for("critic", type(n)), "t": time.strftime("%Y-%m-%dT%H:%M:%S"), **view}


def rank(gallery: Path, owner: dict[str, dict], *, client=None, fresh: bool = False, quiet: bool = False) -> dict:
    """Review changed edits, rate new notes' moods, and write `ai` + `mood` into edits.json and new.json.
    Returns {id: combined score 0..1} for every edit on either page."""
    from . import sitecats
    from .ai.gemini import BudgetExceeded, make_client

    say = (lambda *a: None) if quiet else (lambda *a: print(*a, flush=True))
    store_path = _store_path()
    store = load_store(store_path)
    manifests = {}
    for name in ("edits.json", "new.json"):
        p = gallery / name
        if p.exists():
            manifests[name] = json.loads(p.read_text())
    entries: dict[str, dict] = {}
    for m in manifests.values():
        for e in m.get("edits", []):
            entries.setdefault(e["id"], e)
    client = client or make_client()

    todo = []
    for eid, e in entries.items():
        video, fp = _video_of(e, gallery)
        old = store["reviews"].get(eid)
        stale_view = bool(e.get("landscape")) and bool(old) and old.get("view") != "land"  # reviewed letterboxed
        if video.exists() and (fresh or not old or old.get("fp") != fp or stale_view):
            todo.append((eid, e, video, fp))
    if todo and client.available and (why := client.blocked()) is not None:
        # A spend cap: every call would be refused, so don't prepare 84 videos to hear it 84 times (2026-11-29:
        # ~14 min a refresh, the New page waiting on it). The next refresh after the cap lifts reviews them.
        say(f"AI reviewer: skipped, {len(todo)} edit(s) left for later ({why[:120]})")
    elif todo and client.available:
        say(f"AI reviewer: {len(todo)} edit(s) to watch")
        capped: list[str] = []

        def one(job):
            eid, e, video, fp = job
            if client.blocked() is not None:  # a cap hit by another worker: skip the video prep too
                capped.append(eid)
                return eid, None
            try:
                return eid, {**review(client, e, video), "fp": fp}
            except BudgetExceeded:
                capped.append(eid)
                return eid, None
            except Exception as exc:  # noqa: BLE001 - one bad video must not stop the ranking
                return eid, exc

        with ThreadPoolExecutor(max_workers=REVIEW_WORKERS) as pool:
            for eid, got in pool.map(one, todo):
                if got is None:
                    continue
                if isinstance(got, Exception):
                    say(f"  {eid}: no review ({type(got).__name__}: {got})")
                    continue
                store["reviews"][eid] = got
                say(f"  {eid}: {got['score']}/10  {got['summary'][:90]}")
                store_path.write_text(json.dumps(store, indent=1, ensure_ascii=False) + "\n")
        if capped:
            say(f"AI reviewer: spend cap; {len(capped)} edit(s) left for later ({(client.blocked() or '')[:120]})")
    elif todo:
        say(f"AI reviewer: no Gemini key; {len(todo)} edit(s) left unreviewed")

    notes = {eid: (r.get("note") or "").strip() for eid, r in owner.items() if (r.get("note") or "").strip()}
    unknown = {eid: n for eid, n in notes.items() if note_hash(n) not in store["moods"]}
    if unknown and client.available and client.blocked() is None:
        text = "\n\n".join(f"[{eid}] verdict: {owner[eid].get('r') or 'none'}\n{n}" for eid, n in unknown.items())
        try:
            got = client.generate("analysis", MOOD_PROMPT.format(notes=text), Moods, temperature=0.0)
            for it in got.items:
                if it.id in unknown:
                    store["moods"][note_hash(unknown[it.id])] = round(max(-1.0, min(1.0, it.mood)), 2)
        except Exception as exc:  # noqa: BLE001 - the word list stands in
            say(f"note moods: {type(exc).__name__}: {exc}; using the word list")
    for n in unknown.values():
        store["moods"].setdefault(note_hash(n), round(lex_mood(n), 2))
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(json.dumps(store, indent=1, ensure_ascii=False) + "\n")

    scores: dict[str, float] = {}
    for name, m in manifests.items():
        for e in m.get("edits", []):
            rv = store["reviews"].get(e["id"])
            e.pop("ai", None)
            e.pop("mood", None)
            if rv:
                e["ai"] = {"score": rv["score"], "summary": rv["summary"], "problems": rv["problems"]}
            n = notes.get(e["id"])
            if n:
                e["mood"] = {"h": note_hash(n), "s": store["moods"].get(note_hash(n), 0.0)}
            s = score(owner.get(e["id"]), rv, e.get("mood", {}).get("s") if n else None)
            if s is not None:
                scores[e["id"]] = s
        sitecats.apply(m)  # `cat` per edit + the page's category chips (sitecats.py, after `ai` so its summary counts)
        (gallery / name).write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
    return scores


def print_ranking(scores: dict[str, float], owner: dict[str, dict], titles: dict[str, str]) -> None:
    store = load_store()
    reviewed = [k for k in scores if owner.get(k, {}).get("r") or (owner.get(k, {}).get("note") or "").strip()]
    print(f"\nRANKED ({len(reviewed)} reviewed: {YOU_WEIGHT:.0%} your verdict + note mood, "
          f"{1 - YOU_WEIGHT:.0%} AI reviewer)")
    for i, k in enumerate(sorted(reviewed, key=lambda k: -scores[k]), 1):
        r = owner.get(k, {})
        rv = store["reviews"].get(k, {})
        mood = store["moods"].get(note_hash(r.get("note") or ""), None) if (r.get("note") or "").strip() else None
        print(f"{i:3}. {round(100 * scores[k]):3}  {k:<44} you {r.get('r') or '-':<4}"
              + (f" mood {mood:+.1f}" if mood is not None else "          ")
              + (f"  AI {rv['score']:.1f}" if rv else "  AI -"))
    left = [k for k in titles if k not in reviewed]
    if left:
        print(f"\nNEW (no verdict, no note): {len(left)}")
        for k in left:
            print(f"     {k}")


if __name__ == "__main__":
    from .sitegallery import main

    main(["rank", *sys.argv[1:]])

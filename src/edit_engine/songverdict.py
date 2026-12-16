"""The user's verdicts on songs heard inside finished edits, read from their site ratings.

The user rates whole edits on michael-han.com/edits, and many notes are about the song: "Wrong song", "Song doesn't
fit", "song sucks", "hate this song genre", or "Song fits", "great music". On 2026-12-02 most of 60 new edits came
back "wrong song" ("your song selection is mostly atrocious stick to trending tiktok audios"). This module turns
those notes into per-song verdicts so the music catalog stops offering a song the user rejected inside an edit and
prefers songs they liked there:

    python -m edit_engine.songverdict            # refresh work/feedback/song_verdicts.json, print the summary
    python -m edit_engine.songverdict show STEM  # the edits that used a song and what the user said

Edit -> song: the newest job in work/jobs named after the edit (`<stamp>-<kind>-<edit id>`), whose plan.json names
the song file; else a catalog song whose `used_by` topic starts the edit id. Verdict per edit: "bad" when the note
complains about the song's choice (not its timing or mix), "good" when it praises the song, or when the edit is
loved and the note says nothing against the song; otherwise none.
"""

from __future__ import annotations

import json
import re
import sys
import time
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "work" / "feedback" / "song_verdicts.json"
RATINGS = ROOT / "work" / "feedback" / "site_edits_ratings.json"
JOBS = ROOT / "work" / "jobs"
STALE_S = 6 * 3600

_SONG = r"(?:song|songs|music|musci|mussci|musifc|audio|track|genre)"
# complaints about the CHOICE of song, not its timing ("music should start earlier") or its mix
_BAD = [
    r"wrong song", r"song does ?n'?t fit", r"song doesnt fit",
    rf"\b{_SONG}\b[^.;!?]{{0,45}}?\b(?:does ?n'?t|doesn ?t|does not|doens'?t|dosent|dont|don'?t)\s*(?:really |fully |quite |exactly )?(?:fit|match|make sense)",
    rf"\b{_SONG}\b[^.;!?]{{0,30}}?\b(?:sucks|awful|atrocious|horrible|terrible|corny|bad|not good|not great|"
    r"isn'?t amazing|isnt amazing|not amazing|not super compelling|could be better|can be better|"
    r"could fit better|could be improved|coudl bei mproved|could be diff|can be diff|could be bit diff)",
    rf"\b(?:bad|awful|horrible|wrong|corny|hate|hate this|strange)\s+(?:this\s+)?{_SONG}\b",
    rf"\bbetter\s+{_SONG}\b", rf"\bdiff(?:erent)?\s+{_SONG}\b", rf"\b{_SONG}\s+(?:can|could)\s+be\s+(?:diff|better|more)",
    rf"(?:do ?n'?t|don t|dont|not sure (?:if )?i) (?:really )?(?:love|like)\s+(?:the\s+|this\s+)?{_SONG}",
    r"don ?t use this type of music", r"horrible song", r"song bad", r"smth could fit better",
    rf"\bdislike (?:the |this )?{_SONG}", rf"\b{_SONG}\s+too\s+(?:slow|boring|corny|soft|sad|generic)",
    r"(?:don'?t|dont|do not) think\w* (?:the |this |that |o )?song fits", r"\bsong does ?n'?t\W*$",
]
_GOOD = [
    r"\bsong fits", r"good song", r"great song", r"\b(?:like|love)s? the song", r"music (?:is |was )?(?:good|great|fine)",
    r"good music", r"great music", r"nice music", r"music choice", r"good choice of [a-z ]{0,20}music",
    r"song is fine", r"\blike the music", r"\blove the music", r"great track", r"clip selection and music",
]
_BAD_RE = re.compile("|".join(f"(?:{p})" for p in _BAD), re.I)
_GOOD_RE = re.compile("|".join(f"(?:{p})" for p in _GOOD), re.I)
_JOB_RE = re.compile(r"^\d{8}-\d{6}-[a-z]+-(.+)$")


def classify(rating: str, note: str) -> str:
    """'bad' | 'good' | '' for one edit's song, from the user's verdict and note on that edit."""
    note = (note or "").replace("’", "'")
    if _BAD_RE.search(note):
        return "bad"
    if _GOOD_RE.search(note):
        return "good"
    if rating == "love" and not re.search(rf"\b{_SONG}\b", note, re.I):
        return "good"  # loved, and nothing said about the song
    return ""


def _job_names(jobs: Path) -> dict[str, Path]:
    """Edit name -> its newest job dir with a plan.json."""
    out: dict[str, Path] = {}
    if not jobs.is_dir():
        return out
    for d in sorted(jobs.iterdir()):
        m = _JOB_RE.match(d.name)
        if m and (d / "plan.json").is_file():
            out[m.group(1)] = d
    return out


def plan_song(job: Path) -> str:
    """The stem of the job's main song ('' when the plan names none)."""
    try:
        plan = json.loads((job / "plan.json").read_text())
    except (OSError, ValueError):
        return ""
    audio = plan.get("audio") or {}
    music = (audio.get("mix") or {}).get("music") or []
    path = audio.get("source_path") or (music[0].get("path") if music else "")
    return Path(path).stem if path else ""


def edit_songs(edit_ids, catalog_songs: list[dict], jobs: Path = JOBS) -> dict[str, str]:
    """Edit id -> catalog song stem, for the edits that can be traced to one."""
    names = _job_names(jobs)
    stems = {s["stem"] for s in catalog_songs}
    by_topic = sorted(((u, s["stem"]) for s in catalog_songs for u in (s.get("used_by") or [])),
                      key=lambda x: -len(x[0]))
    out = {}
    for eid in edit_ids:
        job = names.get(eid)
        if job is None:  # a spec named shorter than the edit, or the other way round
            near = [n for n in names if len(n) > 6 and (eid.startswith(n) or n.startswith(eid))]
            job = names[max(near, key=len)] if near else None
        stem = plan_song(job) if job else ""
        if stem not in stems:
            stem = next((st for u, st in by_topic if len(u) > 2 and (eid == u or eid.startswith(u + "-"))), "")
        if stem:
            out[eid] = stem
    return out


def compute(ratings: dict[str, dict], catalog_songs: list[dict], jobs: Path = JOBS) -> dict:
    """{stem: {"bad": [edit ids], "good": [...], "loved": [...], "notes": {edit id: note}}} from the user's site
    ratings. "loved": edits rated love whose note doesn't reject the song (the user, 2026-12-15: "all the edits I've
    liked, make sure it frequently uses the songs in them")."""
    songs_of = edit_songs(list(ratings), catalog_songs, jobs)
    out: dict[str, dict] = {}
    for eid, v in sorted(ratings.items(), key=lambda kv: str(kv[1].get("t", ""))):
        stem = songs_of.get(eid)
        if not stem:
            continue
        verdict = classify(v.get("r", ""), v.get("note", ""))
        loved = v.get("r") == "love" and verdict != "bad"
        if not verdict and not loved:
            continue
        e = out.setdefault(stem, {"bad": [], "good": [], "loved": [], "notes": {}})
        if verdict:
            e[verdict].append(eid)
        if loved:
            e["loved"].append(eid)
        if (v.get("note") or "").strip():
            e["notes"][eid] = v["note"].strip()[:160]
    return out


@lru_cache(maxsize=1)
def recent_songs(n: int = 8) -> tuple[str, ...]:
    """Song stems of the `n` newest edits in work/jobs, so back-to-back edits don't share a song."""
    if not JOBS.is_dir():
        return ()
    names = _job_names(JOBS)
    newest = sorted(names.values(), key=lambda d: d.name, reverse=True)[:n]
    return tuple(s for s in (plan_song(d) for d in newest) if s)


def refresh(path: Path = OUT) -> dict:
    """Recompute from the pulled site ratings (the user's own browsers) and save. {} when there are none."""
    from . import musiccatalog
    from .siteratings import owner_ratings

    if not RATINGS.exists():
        return {}
    try:
        ratings = owner_ratings(json.loads(RATINGS.read_text()))
    except (OSError, ValueError):
        return {}
    if not ratings:
        return {}
    data = {"updated": time.strftime("%Y-%m-%d %H:%M"), "songs": compute(ratings, musiccatalog.songs())}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    load.cache_clear()
    return data["songs"]


@lru_cache(maxsize=1)
def load() -> dict[str, dict]:
    """Per-song verdicts; recomputed here when older than STALE_S and the ratings are on this machine."""
    try:
        stale = time.time() - OUT.stat().st_mtime > STALE_S and RATINGS.exists()
    except OSError:
        stale = RATINGS.exists()
    if stale:
        try:
            got = refresh()
            # {} = the ratings can't be read here (the mini lists none of the user's browsers): keep the saved
            # verdicts. Returning {} made every loved song "not trending" once the file was 6 h old (2026-12-15).
            if got:
                return got
        except Exception as e:  # noqa: BLE001 - verdicts help ranking; never block a pick
            print(f"(song verdicts not refreshed: {e})", file=sys.stderr)
    try:
        return json.loads(OUT.read_text()).get("songs", {})
    except (OSError, ValueError):
        return {}


def main(argv: list[str]) -> int:
    if argv[:1] == ["show"] and len(argv) > 1:
        v = load().get(argv[1])
        if not v:
            print(f"{argv[1]}: no verdict inside an edit")
            return 0
        for k in ("bad", "good"):
            for eid in v[k]:
                print(f"{k:4s} {eid}: {v['notes'].get(eid, '')}")
        return 0
    data = refresh()
    bad = sorted((s for s, v in data.items() if v["bad"]), key=lambda s: -len(data[s]["bad"]))
    good = [s for s, v in data.items() if v["good"] and not v["bad"]]
    print(f"{len(data)} songs with a verdict inside an edit -> {OUT}\n"
          f"  {len(bad)} the user rejected in an edit, {len(good)} only liked")
    for s in bad[:40]:
        print(f"  bad  {s}: {', '.join(data[s]['bad'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

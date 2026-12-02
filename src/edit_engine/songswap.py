"""Swap the song under a story / mog / treatment spec: a copy named for the new song, the song's drop re-timed.

The user, 2026-12-02, after rating ~60 edits mostly "wrong song": "you can redo a lot just with very different songs".
A song change is the most common fix, so it is one step:

    python -m edit_engine.songswap SPEC STEM [--payoff T] [--name NAME] [--drop D]

- STEM is a catalog song (music_catalog.json). Its file is copied into the spec's project (assets/<p>/music/), so a
  whole job on the mini uploads it with the project.
- A spec timed by `drop` (the song second that lands on the first montage frame) gets the new song's strongest drop.
- A long-take spec timed by `start` (song second at frame 0; its payoff take was put on a hit of the old song) keeps
  the payoff on a hit: T = the payoff's timeline second (`--payoff`, else estimated as the old song's first drop
  after its start minus that start), and the new start = the new song's strongest drop at or after T, minus T.
- The copy is `<name without the old song's words>-<new song>.json` beside the original (the queue's naming rule);
  the original spec and its render are never touched. Song-only fields of the old song (bpm, scene) are dropped.
- The new song passes `musiccatalog.song_guard` (no hard-no genre, no title pun) before anything is written.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

from . import musiccatalog
from .config import REPO_ROOT

CACHE = REPO_ROOT / "work" / "cache"
AUDIO_EXTS = (".m4a", ".wav", ".flac", ".mp3", ".opus", ".webm", ".ogg")


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.replace("'", "").replace("’", "")).encode("ascii", "ignore").decode()
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")


def song_file(stem: str) -> Path:
    """The song's file on disk: the shared library first, then any project's music folder."""
    for d in [REPO_ROOT / "assets" / "music-library" / "music"] + sorted((REPO_ROOT / "assets").glob("*/music")):
        for ext in AUDIO_EXTS:
            p = d / f"{stem}{ext}"
            if p.exists():
                return p
    raise SystemExit(f"no file for song {stem} under assets/*/music")


def drops_of(path: Path) -> list[float]:
    """Drops strongest first (musictaste: the loudness jump, plus the engine's drops when its analysis is cached)."""
    from .musictaste import song_info

    return list(song_info(path, CACHE)["drops"])


def short_title(title: str, words: int = 4) -> str:
    """The title's words (variants in brackets dropped); a long title keeps its first three."""
    w = slug(re.sub(r"\s*[\(\[].*?[\)\]]", "", title)).split("-")
    return "-".join(w if len(w) <= words else w[:3])


def new_name(old: str, old_title: str, title: str) -> str:
    """The old name minus the old song's title words, plus the new song's ('kipchoge-born-to-run-1-59-40' with Born
    to Run -> Montagem Infernia: 'kipchoge-1-59-40-montagem-infernia')."""
    parts = old.split("-")
    gone = [w for w in slug(re.sub(r"\s*[\(\[].*?[\)\]]", "", old_title)).split("-") if w]
    for n in range(len(gone), 0, -1):  # the longest run of the old title's words that the name contains
        # never at the start: that is the topic (pacific-rim-... keeps 'pacific-rim' though the old song was the
        # Pacific Rim theme)
        hit = next((i for i in range(1, len(parts) - n + 1) if parts[i:i + n] == gone[:n]), None)
        if hit is not None and n >= min(2, len(gone)):
            parts = parts[:hit] + parts[hit + n:]
            break
    return "-".join(p for p in parts if p) + "-" + short_title(title)


def pick_start(drops: list[float], payoff: float) -> tuple[float, float]:
    """(start, drop used): the strongest drop the payoff can reach (at or after it), else the latest one."""
    ok = [d for d in drops if d >= payoff - 0.05]
    d = ok[0] if ok else max(drops)
    return round(max(0.0, d - payoff), 2), d


def swap(spec_path: Path, stem: str, *, payoff: float | None = None, name: str | None = None,
         drop: float | None = None, why: str = "") -> Path:
    spec = json.loads(spec_path.read_text())
    project = spec_path.parent.parent
    song = dict(spec["song"])
    cat = {s["stem"]: s for s in musiccatalog.songs()}
    if stem not in cat:
        raise SystemExit(f"{stem} is not in the music catalog (tag it first: trendlib tag / music_catalog.json)")
    new = cat[stem]
    refusals, notes = musiccatalog.song_guard(f"music/{stem}.m4a", topic=project.name)
    if refusals:
        raise SystemExit("; ".join(refusals))

    src = song_file(stem)
    dest = project / "music" / src.name
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    drops = [drop] if drop is not None else drops_of(dest)

    old_stem = Path(song["path"]).stem
    old_title = cat.get(old_stem, {}).get("title") or old_stem.replace("_", " ")
    timing: str
    out = {k: v for k, v in song.items() if k not in ("bpm", "scene", "drop", "start")}
    out["path"] = f"music/{dest.name}"
    if song.get("drop") is not None or song.get("start") is None and payoff is None:
        out["drop"] = round(drops[0], 2)
        timing = f"drop {out['drop']:.2f} s on the first montage frame"
    else:
        if payoff is None:  # where the old song's hit landed
            old_file = project / song["path"]
            old_start = float(song.get("start") or 0.0)
            after = [d for d in drops_of(old_file) if d > old_start + 1.0] if old_file.exists() else []
            payoff = round(min(after) - old_start, 2) if after else 0.0
        out["start"], used = pick_start(drops, payoff)
        timing = f"from {out['start']:.2f} s so its drop ({used:.2f} s) lands on the payoff at {payoff:.2f} s"

    spec["song"] = out
    spec["name"] = name or new_name(spec.get("name") or spec_path.stem, old_title, new["title"])
    line = (f"Song swap ({why or 'the user, 2026-12-02: wrong song; trending TikTok audios only'}): "
            f"{old_title} -> {new['title']} ({new.get('artist', '')}), {timing}.")
    spec["notes"] = (line + " " + (spec.get("notes") or "")).strip()
    target = spec_path.with_name(f"{spec['name']}.json")
    if target.exists():
        raise SystemExit(f"{target} exists already")
    target.write_text(json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    for n in notes:
        print(n)
    print(f"{target}: {line}")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.songswap")
    ap.add_argument("spec", type=Path)
    ap.add_argument("stem")
    ap.add_argument("--payoff", type=float, help="timeline second of the long take's payoff (start-timed specs)")
    ap.add_argument("--drop", type=float, help="the new song's drop, when the measured one is wrong")
    ap.add_argument("--name")
    ap.add_argument("--why", default="")
    a = ap.parse_args(argv)
    swap(a.spec, a.stem, payoff=a.payoff, name=a.name, drop=a.drop, why=a.why)
    return 0


if __name__ == "__main__":
    sys.exit(main())

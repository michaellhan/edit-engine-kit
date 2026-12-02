"""Measure each niche's editing craft from its best-performing small-account videos.

For every niche in the database: take up to SAMPLES verified videos (highest views per follower from small
accounts, one per creator), download them (yt-dlp, into work/niches/media/<id>/, git-ignored), and

1. measure them with `reference.analyze_reference` (cut rate, shot lengths, cuts on beat, flashes, shakes,
   slow-motion share, grade, letterbox, on-screen text) -> evidence "measured";
2. with a Gemini key, have the analysis model watch them at 8 fps and describe hook, transitions, text,
   grade, structure, footage and audio -> evidence "model_observed" (one call per niche, cached).

Results go to niches/data/craft/<id>.json (small, checked in) and are merged by `niches.build`. Downloads are
statistics-only inputs: no frame or sound from a reference is ever reused in an edit. Run under `heavy`.
"""

from __future__ import annotations

import json
import logging
import shutil
import statistics
import subprocess
from pathlib import Path

from pydantic import BaseModel, Field

from ..config import REPO_ROOT
from .build import DATA_DIR, SMALL_MAX_FOLLOWERS

log = logging.getLogger(__name__)

SAMPLES = 3
MEDIA_DIR = REPO_ROOT / "work" / "niches" / "media"


def pick_samples(videos: list[dict], k: int = SAMPLES) -> list[dict]:
    """Best views-per-follower small-account videos, one per creator; topped up with the most viewed."""
    def small(v: dict) -> bool:
        return v.get("author_followers") is not None and v["author_followers"] <= SMALL_MAX_FOLLOWERS
    out, handles = [], set()
    ranked = (sorted((v for v in videos if small(v)), key=lambda v: -(v.get("views_per_follower") or 0))
              + sorted((v for v in videos if not small(v)), key=lambda v: -(v.get("views") or 0)))
    for v in ranked:
        if v["handle"] not in handles and (v.get("duration_s") or 0) <= 120:
            out.append(v)
            handles.add(v["handle"])
        if len(out) == k:
            break
    return out


def download(url: str, dest: Path) -> Path | None:
    vid = url.rstrip("/").split("/")[-1]
    out = dest / f"{vid}.mp4"
    if out.exists() and out.stat().st_size > 10_000:
        return out
    dest.mkdir(parents=True, exist_ok=True)
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        return None
    try:
        subprocess.run([ytdlp, "-q", "--no-warnings", "-f", "mp4/best", "-o", str(out), url],
                       capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return None
    return out if out.exists() and out.stat().st_size > 10_000 else None


def measure(paths: list[Path], urls: list[str]) -> dict:
    from ..reference import _tint, analyze_reference

    per = []
    for p, u in zip(paths, urls, strict=True):
        try:
            m = analyze_reference(p)
        except Exception as e:  # noqa: BLE001 - one broken sample must not stop the niche
            log.warning("measure failed %s: %s", p.name, e)
            continue
        per.append({"url": u, "duration_s": round(m.duration, 2), "cuts_per_second": m.cuts_per_second,
                    "median_shot_s": m.median_shot_s, "first_cut_s": m.cuts[0] if m.cuts else round(m.duration, 2),
                    "tempo_bpm": m.tempo or None, "beats_per_cut": m.beats_per_cut or None,
                    "on_beat": m.on_beat if m.tempo else None, "flash_rate": m.flash_rate,
                    "shake_rate": m.shake_rate, "slowmo_share": m.slowmo_share, "luma": m.luma,
                    "saturation": m.saturation, "lab_a": m.lab_a, "lab_b": m.lab_b, "letterbox": m.letterbox,
                    "text_share": m.text_share, "text_band": m.text_band})
    if not per:
        return {}

    def med(k: str) -> float | None:
        vals = [x[k] for x in per if x.get(k) is not None]
        return round(float(statistics.median(vals)), 3) if vals else None
    bands = [x["text_band"] for x in per if x["text_band"]]
    a, b = med("lab_a") or 0.0, med("lab_b") or 0.0
    tint, strength = _tint(a, b)
    return {"n_videos": len(per), "videos": [x["url"] for x in per],
            **{k: med(k) for k in ("duration_s", "cuts_per_second", "median_shot_s", "first_cut_s", "tempo_bpm",
                                   "beats_per_cut", "on_beat", "flash_rate", "shake_rate", "slowmo_share", "luma",
                                   "saturation", "letterbox", "text_share")},
            "tint": f"{tint} (strength {strength})" if strength else "neutral",
            "text_band": max(set(bands), key=bands.count) if bands else "",
            "per_video": per}


class WatchedCraft(BaseModel):
    hook: str = Field(description="What happens in the first 2 seconds that stops the scroll (be concrete)")
    structure: str = Field(description="The arc across the video: intro / build / drop / ending, with rough times")
    transitions: str = Field(description="Transition types seen (hard cut, flash, whip, zoom, glitch, fade...)")
    effects: str = Field(description="Effects seen: shake, zoom punch, speed ramp, RGB split, blur, overlays")
    text: str = Field(description="On-screen text: wording style, font feel, position, timing; 'none' if none")
    grade: str = Field(description="Colour grade / look: contrast, saturation, tint, grain, letterbox")
    footage: str = Field(description="Kinds of footage used (interviews, broadcast, film scenes, stock, stills)"
                                     " and where it likely comes from")
    audio: str = Field(description="Music character, any speech/quote over it, how cuts relate to the music")
    why_it_works: str = Field(description="One or two sentences: why viewers watch to the end (your reading)")


WATCH_PROMPT = """You are an expert short-form video editor studying high-performing TikTok edits in the niche
"{name}". Watch the {n} video(s) closely (sampled at 8 fps) and describe the editing craft they share.
Be concrete and specific to what you actually see and hear; do not speculate beyond the videos. If the videos
differ, say how. Measured numbers for context (from our own analysis): {measured}"""


def watch(name: str, paths: list[Path], measured: dict) -> list[dict]:
    from ..ai.gemini import GeminiUnavailable, make_client, video_image

    client = make_client(max_calls=4)
    if not client.available:
        return []
    keep = {k: v for k, v in measured.items() if k not in ("per_video", "videos")}
    try:
        w = client.generate("analysis", WATCH_PROMPT.format(name=name, n=len(paths), measured=json.dumps(keep)),
                            WatchedCraft, images=[video_image(p, f"video {i + 1}:") for i, p in enumerate(paths)],
                            temperature=0.2)
    except GeminiUnavailable as e:
        log.warning("watch failed for %s: %s", name, e)
        return []
    src = f"Gemini {client.model_for('analysis')} at 8 fps on {len(paths)} sample(s)"
    return [{"aspect": k, "claim": v, "evidence": "model_observed", "source": src}
            for k, v in w.model_dump().items() if v and v.strip().lower() not in ("none", "n/a")]


def run(ids: list[str] | None = None, use_gemini: bool = True, force: bool = False,
        download_only: bool = False) -> None:
    db = json.loads((DATA_DIR / "niches.json").read_text())
    (DATA_DIR / "craft").mkdir(exist_ok=True)
    for n in db["niches"]:
        if ids and n["id"] not in ids:
            continue
        out = DATA_DIR / "craft" / f"{n['id']}.json"
        if out.exists() and not force:
            continue
        samples = pick_samples(n.get("videos", []))
        got = [(download(v["url"], MEDIA_DIR / n["id"]), v["url"]) for v in samples]
        got = [(p, u) for p, u in got if p]
        if download_only:
            log.info("%s: %d/%d samples downloaded", n["id"], len(got), len(samples))
            continue
        if not got:
            log.warning("%s: no sample could be downloaded", n["id"])
            continue
        measured = measure([p for p, _ in got], [u for _, u in got])
        watched = watch(n["name"], [p for p, _ in got[:2]], measured) if use_gemini and measured else []
        out.write_text(json.dumps({"niche": n["id"], "measured": measured or None, "model_observed": watched},
                                  indent=1, ensure_ascii=False) + "\n")
        log.info("%s: measured %d, watched %d claims", n["id"], (measured or {}).get("n_videos", 0), len(watched))

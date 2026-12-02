"""The user's taste as a persistent, evolving model: principles with evidence, statistics over rated work, and
measurable checks run on every finished edit.

Ratings alone say *what* the user liked; the model keeps *why*. `taste_model.json` holds hand-curated principles
(statement, reason, confidence, the verdicts and the user's own words that support or contradict each), open
hypotheses to test next, and a feature list for every rated item (technique, subject, form, issues). This module:

- `ingest`   reads every rating source (review pages' ratings.json, the site gallery's pulled ratings) and lists
             items that are rated but not yet described, so they can be tagged; recomputes feature statistics.
- `report`   writes docs/TASTE.md: principles by confidence, loved / rejected techniques and forms, hypotheses.
- `brief`    the text block a director prompt or a spec author reads before designing anything.
- `check`    the measurable principles on a finished edit (mp4 + its plan when available): person first, full
             frame, intro speech without a foreign music bed, no level jumps, the drop lifts (loudest after a
             silence), effects at most half the runtime, ending on footage without captions, loop rhyme.

Checks are deliberately cheap (sampled frames at low resolution, RMS loudness in 0.1 s windows) so they can run
after every render. They flag; they never block a render.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .config import get_settings
from .siteratings import owner_ratings

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).with_name("taste_model.json")
SCORES = {"love": 1.0, "ok": 0.25, "no": -1.0}
PRIOR_N = 1.0  # a feature seen once moves halfway from neutral

FPS = 30
HOP = 0.1  # loudness window, seconds
SILENCE_DB = -40.0
JUMP_DB = 8.0  # a persistent step this big (median of 1.5 s before vs after) in music-only stretches = "music jumps / changes volume"
DROP_LIFT_DB = 4.0
BAND_MIN = 0.08  # a static band at least this tall (fraction of height) top or bottom is a letterbox / square
# blurred-fill band (taste._fill_edge, on 108x192 frames): every row softer than FILL_SOFT x the middle rows' detail
# and no 5x9 patch above FILL_PATCH x it, then a straight edge (>= FILL_EDGE of the columns change by FILL_STEP)
# into a picture at least FILL_SHARP as detailed; a band on one side only counts when dimmed below FILL_DIM of the
# picture's brightness and the far side has an edge (>= FILL_MIRROR of the columns) at the mirrored row
FILL_SOFT, FILL_PATCH, FILL_SHARP, FILL_EDGE, FILL_STEP, FILL_DIM, FILL_MIRROR = 0.5, 1.0, 0.6, 0.7, 0.06, 0.55, 0.55
FACE_MIN, FACE_MAX = 0.06, 0.6  # readable face height as a fraction of the frame (bigger = extreme close-up)
FX_SHARE_MAX = 0.5


# --- the model -------------------------------------------------------------------------------------------------

def load_model(path: Path = MODEL_PATH) -> dict:
    return json.loads(path.read_text())


def save_model(model: dict, path: Path = MODEL_PATH) -> None:
    path.write_text(json.dumps(model, indent=1, ensure_ascii=False) + "\n")


@dataclass
class Rating:
    source: str  # "review:<folder>" or "site"
    item: str  # model item id (after aliases)
    verdict: str  # love / ok / no
    note: str = ""
    t: str = ""


def _repo() -> Path:
    return Path(__file__).resolve().parents[2]


def collect_ratings(model: dict) -> list[Rating]:
    """Every edit verdict the user has given, newest per item and source. Music ratings stay with musiccatalog."""
    root = _repo()
    aliases = model.get("aliases", {})
    out: list[Rating] = []
    for f in sorted((root / "output").glob("**/ratings.json")):
        folder = f.parent.relative_to(root / "output").as_posix()
        if folder.startswith("music-"):
            continue
        try:
            data = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for key, v in (data.get("ratings") or {}).items():
            if not isinstance(v, dict) or v.get("r") not in SCORES:
                continue
            item = aliases.get(key, Path(key).stem)
            out.append(Rating(f"review:{folder}", item, v["r"], (v.get("note") or "").strip(), v.get("t", "")))
    site = get_settings().work_dir / "feedback" / "site_edits_ratings.json"
    if site.exists():
        try:
            data = json.loads(site.read_text())
        except json.JSONDecodeError:
            data = {}
        for key, v in owner_ratings(data).items():  # the user's browsers only: the gallery is open to everyone
            if isinstance(v, dict) and v.get("r") in SCORES:
                out.append(Rating("site", aliases.get(key, key), v["r"], (v.get("note") or "").strip(), v.get("t", "")))
    return out


def feature_stats(model: dict, ratings: list[Rating]) -> dict[str, dict]:
    """Per feature (technique:x, form:y, issue:z ...): count, verdicts, shrunk mean score in [-1, 1]."""
    items = model.get("items", {})
    acc: dict[str, dict] = {}
    for r in ratings:
        for feat in items.get(r.item, {}).get("features", []):
            a = acc.setdefault(feat, {"n": 0, "sum": 0.0, "verdicts": {}, "items": []})
            a["n"] += 1
            a["sum"] += SCORES[r.verdict]
            a["verdicts"][r.verdict] = a["verdicts"].get(r.verdict, 0) + 1
            a["items"].append(r.item)
    for a in acc.values():
        a["score"] = round(a["sum"] / (a["n"] + PRIOR_N), 3)
    return dict(sorted(acc.items(), key=lambda kv: -kv[1]["score"]))


def untagged(model: dict, ratings: list[Rating]) -> list[Rating]:
    items = model.get("items", {})
    return [r for r in ratings if r.item not in items]


def ingest(model: dict | None = None) -> dict:
    model = model or load_model()
    ratings = collect_ratings(model)
    stats = feature_stats(model, ratings)
    out = get_settings().work_dir / "taste"
    out.mkdir(parents=True, exist_ok=True)
    (out / "ratings.json").write_text(json.dumps([asdict(r) for r in ratings], indent=1, ensure_ascii=False))
    (out / "stats.json").write_text(json.dumps(stats, indent=1))
    todo = untagged(model, ratings)
    print(f"{len(ratings)} edit verdicts, {len(stats)} features, {len(todo)} rated items without features")
    for r in todo:
        print(f"  untagged: {r.item} ({r.source}) {r.verdict}: {r.note[:90]}")
    return {"ratings": ratings, "stats": stats, "untagged": todo}


def brief(model: dict | None = None, stats: dict | None = None, limit: int = 12) -> str:
    """The block a director reads before designing: principles (by confidence) and what the ratings say."""
    model = model or load_model()
    if stats is None:
        stats = feature_stats(model, collect_ratings(model))
    lines = ["THE USER'S TASTE (principles from their own verdicts and words; obey them):"]
    for p in sorted(model["principles"], key=lambda p: -p["confidence"])[:limit]:
        lines.append(f"- {p['statement']} -> {p['prompt']}")
    tech = {k.split(":", 1)[1]: v for k, v in stats.items() if k.startswith("technique:")}
    loved = [k for k, v in tech.items() if v["score"] >= 0.4]
    rejected = [k for k, v in tech.items() if v["score"] <= -0.4]
    if loved:
        lines.append("Techniques the user loved (only where the premise calls for them): " + ", ".join(loved))
    if rejected:
        lines.append("Techniques the user rejected (do not use): " + ", ".join(rejected))
    issues = [k.split(":", 1)[1] for k, v in stats.items() if k.startswith("issue:") and v["n"] >= 1]
    if issues:
        lines.append("Failures the user has called out before (never repeat): " + ", ".join(issues))
    return "\n".join(lines)


def report(path: Path | None = None) -> Path:
    model = load_model()
    ratings = collect_ratings(model)
    stats = feature_stats(model, ratings)
    path = path or _repo() / "docs" / "TASTE.md"
    out = ["# The user's taste model", "",
           "Generated by `python -m edit_engine.taste report` from `src/edit_engine/taste_model.json` and every rating "
           "source. Edit the JSON (principles, evidence, item features), not this file.", "",
           f"{len(ratings)} edit verdicts so far. Principles, most certain first:", ""]
    for p in sorted(model["principles"], key=lambda p: -p["confidence"]):
        out.append(f"## {p['statement']}")
        out.append(f"*{p['id']}, confidence {p['confidence']:.2f}.* {p['why']}")
        out.append("")
        for e in p.get("evidence", []):
            q = f": \"{e['quote']}\"" if e.get("quote") else ""
            out.append(f"- {e['item']} ({e['verdict']}){q}")
        for e in p.get("against", []):
            out.append(f"- AGAINST {e['item']} ({e['verdict']}): {e.get('quote', '')}")
        if p.get("checks"):
            out.append(f"- measured by `taste check`: {', '.join(p['checks'])}")
        out.append(f"- for the director: {p['prompt']}")
        out.append("")
    out += ["## What the ratings say, by feature", "",
            "Score = sum(love 1, ok 0.25, no -1) / (n + 1).", "",
            "| feature | n | love / ok / no | score |", "|---|---|---|---|"]
    for k, v in stats.items():
        vd = v["verdicts"]
        out.append(f"| {k} | {v['n']} | {vd.get('love', 0)} / {vd.get('ok', 0)} / {vd.get('no', 0)} | {v['score']:+.2f} |")
    out += ["", "## Open hypotheses (test them, then promote or drop)", ""]
    for h in model.get("hypotheses", []):
        out.append(f"- **{h['id']}**: {h['claim']} *Test:* {h['test']}")
    path.write_text("\n".join(out) + "\n")
    return path


# --- measurable checks -----------------------------------------------------------------------------------------

@dataclass
class Finding:
    check: str
    level: str  # "fail" breaks a principle, "warn" is worth a look, "info" is a measurement
    message: str
    at: float | None = None  # seconds into the edit


def _probe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def _frames_at(path: Path, times: list[float], w: int, h: int) -> list[np.ndarray]:
    """RGB frames at the given seconds, each decoded with a fast seek (frame-accurate enough for checks)."""
    out = []
    for t in times:
        proc = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{max(0.0, t):.3f}", "-i", str(path),
                               "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                              capture_output=True)
        if len(proc.stdout) == w * h * 3:
            out.append(np.frombuffer(proc.stdout, np.uint8).reshape(h, w, 3))
    return out


def loudness_curve(path: Path, sr: int = 16000) -> np.ndarray:
    """RMS level in dBFS per HOP window of the edit's mixed audio (mono)."""
    proc = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
                           "-f", "f32le", "-"], capture_output=True)
    x = np.frombuffer(proc.stdout, np.float32)
    n = int(sr * HOP)
    if x.size < n:
        return np.full(1, -90.0)
    x = x[: x.size // n * n].reshape(-1, n)
    rms = np.sqrt(np.mean(x.astype(np.float64) ** 2, axis=1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def drop_seconds(plan) -> float | None:
    """Where the edit's drop lands: the first montage / drop clip after a story or intro section."""
    if plan is None:
        return None
    clips = sorted(plan.clips, key=lambda c: c.from_frame)
    for c in clips:
        if c.section in ("montage", "drop") and c.from_frame > 0:
            return c.from_frame / plan.fps
    return None


def _speech_mask(n: int, plan) -> np.ndarray:
    """HOP windows where source audio (dialogue) plays: speech is allowed to move fast, music is not."""
    mask = np.zeros(n, bool)
    if plan is None or not plan.audio or not plan.audio.mix:
        return mask
    for d in plan.audio.mix.dialogue:
        a = int(d.at_frame / plan.fps / HOP)
        b = int((d.at_frame / plan.fps + (d.src_end - d.src_start)) / HOP) + 1
        mask[max(0, a - 3): min(n, b + 3)] = True
    return mask


def guess_drop(db: np.ndarray) -> float | None:
    """Without a plan: the moment whose next 2 s are loudest relative to the sounding 4 s before it."""
    best, at = -1e9, None
    for k in range(int(4.0 / HOP), db.size - int(2.0 / HOP), 2):
        pre = db[k - int(4.0 / HOP): k]
        pre = pre[pre > SILENCE_DB]
        if pre.size < 5:
            continue
        lift = float(np.mean(db[k: k + int(2.0 / HOP)]) - np.mean(pre))
        if lift > best:
            best, at = lift, k * HOP
    return at


def loudest_before_drop(db: np.ndarray, drop: float) -> float:
    """The edit's loudest level before the drop: the 95th percentile of the RMS curve up to the 1.5 s leading
    into it (droplift.py levels a plan against the same figure before its render)."""
    k = int(drop / HOP)
    g = min(k, int(1.5 / HOP))
    return float(np.percentile(db[: max(1, k - g)], 95)) if k > g else -90.0


def drop_level(db: np.ndarray, drop: float) -> float:
    """Mean RMS level of the drop's first 2 s."""
    k = int(drop / HOP)
    post = db[k: k + int(2.0 / HOP)]
    return float(np.mean(post)) if post.size else -90.0


def check_audio(db: np.ndarray, drop: float | None, plan=None) -> list[Finding]:
    found: list[Finding] = []
    if drop is None:
        drop = guess_drop(db)
        if drop is not None:
            found.append(Finding("drop_lift", "info", f"no plan: drop guessed at the biggest lift, {drop:.1f} s", drop))
    # level jumps: a persistent step between the 1.5 s before and after a moment, in music-only stretches
    speech = _speech_mask(db.size, plan)
    w = int(1.5 / HOP)
    steps = np.zeros(db.size)
    for k in range(w, db.size - w):
        t = k * HOP
        if drop is not None and abs(t - drop) <= 1.0:
            continue
        a, b = db[k - w: k], db[k: k + w]
        if speech[k - w: k + w].any() or (a < SILENCE_DB).any() or (b < SILENCE_DB).any():
            continue
        steps[k] = float(np.mean(b) - np.mean(a))  # the mean difference peaks exactly at the edge
    last = -10.0
    for k in range(1, db.size - 1):  # local peaks of |step| above the threshold, at least 1.5 s apart
        m = abs(steps[k])
        if m >= JUMP_DB and m >= abs(steps[k - 1]) and m > abs(steps[k + 1]) and k * HOP - last > 1.5:
            last = k * HOP
            found.append(Finding("level_jumps", "warn",
                                 f"music level {'jumps up' if steps[k] > 0 else 'falls'} {m:.0f} dB and stays", round(last, 2)))
    if drop is not None:
        k = int(drop / HOP)
        post = db[k: k + int(2.0 / HOP)]
        pre = db[max(0, k - int(4.0 / HOP)): k]
        pre_sound = pre[pre > SILENCE_DB]
        if post.size and pre_sound.size:
            lift = float(np.mean(post) - np.mean(pre_sound))
            gap = db[max(0, k - int(1.5 / HOP)): k]
            had_silence = bool(gap.size and np.mean(gap < SILENCE_DB) > 0.2)
            loudest_before = loudest_before_drop(db, drop)
            if had_silence and np.mean(post) < loudest_before + 1.0:
                found.append(Finding("drop_lift", "fail",
                                     f"after the silence the drop ({np.mean(post):.1f} dB) is not the loudest moment "
                                     f"(the edit already reached {loudest_before:.1f} dB before it)", drop))
            elif lift < DROP_LIFT_DB:
                found.append(Finding("drop_lift", "warn", f"the drop lifts only {lift:+.1f} dB over the 4 s before it", drop))
            else:
                found.append(Finding("drop_lift", "info", f"drop lifts {lift:+.1f} dB", drop))
    if plan is not None and plan.audio and plan.audio.mix:
        mix = plan.audio.mix
        for d in mix.dialogue:
            if d.voice_only:
                continue
            a = d.at_frame / plan.fps
            b = a + (d.src_end - d.src_start)
            under = [m for m in mix.music if m.at_frame / plan.fps < b and
                     m.at_frame / plan.fps + (m.src_end - m.src_start) > a]
            if under:
                found.append(Finding("intro_music", "warn",
                                     f"source audio {Path(d.path).name} {d.src_start:.1f}-{d.src_end:.1f} s plays with its "
                                     f"own bed under the song (set voice_only so only the voice is kept)", a))
    return found


def _edge_share(f: np.ndarray, r: int) -> float:
    """Share of the columns whose colour changes across row r (rows r-2 vs r+1): a straight edge runs across them all."""
    return float((np.abs(f[r + 1] - f[r - 2]).max(axis=1) > FILL_STEP).mean())


def _row_peaks(detail: np.ndarray, bh: int = 5, bw: int = 9) -> np.ndarray:
    """Per row, the most detailed bh x bw patch around it (box-filtered detail): one sharp head in a dark row shows."""
    p = np.pad(detail, ((bh // 2, bh // 2), (bw // 2, bw // 2)), mode="edge")
    c = np.pad(p.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    return ((c[bh:, bw:] - c[:-bh, bw:] - c[bh:, :-bw] + c[:-bh, :-bw]) / (bh * bw)).max(axis=1)


def _fill_edge(f: np.ndarray, rowd: np.ndarray, peaks: np.ndarray, mid: float) -> tuple[int, float]:
    """A blurred fill above a fitted picture, seen from the top of `f` (flip it for the bottom): (the row where the
    picture starts, the fill's brightness over the picture's just below) or (0, 0). A fill is soft in every row and
    every patch (no part of the subject is in it) and ends on a straight edge: the picture's top runs across the
    whole width, so nearly every column changes there. A smooth stage backdrop has no such edge (the subject starts
    at a head) or is not soft all the way down (the head is inside it)."""
    h = f.shape[0]
    g = f.mean(axis=2)
    best, score = (0, 0.0), 0.0
    for r in range(max(3, int(np.ceil(BAND_MIN * h))), int(0.45 * h)):
        step = _edge_share(f, r)
        if step < FILL_EDGE or step <= score:
            continue
        below = slice(r + 1, r + 1 + h // 8)
        # the last rows above the edge blend into the picture at 108x192 (and the patches reach 2 rows): skip them
        if (float(rowd[:r - 2].max()) < FILL_SOFT * mid and float(peaks[:max(1, r - 4)].max()) < FILL_PATCH * mid
                and float(rowd[below].mean()) > FILL_SHARP * mid):
            best, score = (r, float(g[:r - 2].mean()) / (float(g[below].mean()) + 1e-3)), step
    return best


def _band_rows(frame: np.ndarray) -> tuple[float, float]:
    """Height fraction of a static band at the top and bottom: a black letterbox, or a blurred fill around a
    fitted picture (stills._blur_fill, a CapCut-style blur background)."""
    f = frame.astype(np.float32) / 255.0
    g = f.mean(axis=2)
    h = g.shape[0]
    row_std = g.std(axis=1)

    def black(rows) -> int:
        rows = list(rows)
        n = 0
        for r in rows:
            if not (g[r].mean() < 0.06 and row_std[r] < 0.03):
                break
            n += 1
        # a letterbox ends on a straight line: the picture starts across the whole width. A dark stage or night
        # sky ends where the subject begins (a head, a skyline), so the rows past it are still mostly black.
        edge = g[rows[n:n + 3]]
        if n and edge.size and float((edge > 0.08).mean()) < 0.5:
            return 0
        return n

    # blurred fill: soft rows (little detail next to the middle of the frame) ending on a straight edge
    detail = np.zeros_like(g)
    detail[:, :-1] += np.abs(np.diff(g, axis=1))
    detail[:-1] += np.abs(np.diff(g, axis=0))
    rowd = detail.mean(axis=1)
    peaks = _row_peaks(detail)
    mid = float(np.median(rowd[h // 3: 2 * h // 3])) + 1e-4
    top = _fill_edge(f, rowd, peaks, mid)
    bot = _fill_edge(f[::-1], rowd[::-1], peaks[::-1], mid)

    def fill(side, other, flipped) -> int:
        r, dim = side
        if not r:
            return 0
        # a fitted picture is centred, so its fill shows top and bottom at the same height. A band found on one side
        # only counts when it is dimmed under the picture (stills darkens its fill to 0.35) and the far side has a
        # straight edge at the mirrored row too. A bright sky above a horizon, a dark lectern under a speaker or a
        # dark banner above a trophy is not that.
        if other[0] and abs(other[0] - r) <= 0.03 * h:
            return r
        mirror = max(_edge_share(flipped, q) for q in range(max(2, r - 3), min(h - 2, r + 4)))
        return r if dim < FILL_DIM and mirror >= FILL_MIRROR else 0
    t = max(black(range(h)), fill(top, bot, f[::-1]))
    b = max(black(range(h - 1, -1, -1)), fill(bot, top, f))
    return t / h, b / h


def check_picture(path: Path, duration: float, plan=None) -> list[Finding]:
    found: list[Finding] = []
    times = [duration * (i + 0.5) / 10 for i in range(10)]
    frames = _frames_at(path, times, 108, 192)
    banded = 0
    for f in frames:
        top, bottom = _band_rows(f)
        if max(top, bottom) >= BAND_MIN:
            banded += 1
    if frames and banded / len(frames) >= 0.5:
        found.append(Finding("full_frame", "fail", f"{banded}/{len(frames)} sampled frames show a band top or bottom "
                             "(picture does not fill 9:16)"))
    # person first
    from .tracking import yunet_detector
    det = yunet_detector()
    if det is not None:
        heads = []
        for f in _frames_at(path, [0.1, 0.4, 0.7, 1.0, 1.3], 540, 960):
            faces = det(f[:, :, ::-1].copy())
            heads += [float(r[3]) / 960 for r in faces]
        readable = [h for h in heads if FACE_MIN <= h <= FACE_MAX]
        if not heads:
            found.append(Finding("person_first", "warn", "no face in the first 1.3 s (open on the person)", 0.0))
        elif not readable:
            found.append(Finding("person_first", "warn",
                                 f"the opening face fills {max(heads):.0%} of the height (extreme close-up hook)", 0.0))
        else:
            found.append(Finding("person_first", "info", f"opens on a face ({max(readable):.0%} of the height)", 0.0))
    # ending
    tail = _frames_at(path, [max(0.0, duration - 0.9), max(0.0, duration - 0.3)], 108, 192)
    if tail and all(t.std() / 255 < 0.04 for t in tail):
        found.append(Finding("ending", "fail", "ends on a flat card instead of footage", duration - 0.5))
    first = _frames_at(path, [0.05], 64, 114)
    last = _frames_at(path, [max(0.0, duration - 0.1)], 64, 114)
    if first and last:
        a = first[0].mean(axis=2).ravel() - first[0].mean()
        b = last[0].mean(axis=2).ravel() - last[0].mean()
        r = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        found.append(Finding("ending", "info", f"loop rhyme (last frame vs first) {r:+.2f}", duration))
    if plan is not None:
        end_f = plan.duration_frames
        for tx in plan.texts:
            if tx.preset == "caption" and tx.from_frame + tx.duration_frames > end_f - 45:
                found.append(Finding("outro_captions", "fail", f"caption \"{tx.text[:40]}\" runs over the last 1.5 s",
                                     tx.from_frame / plan.fps))
        covered = np.zeros(end_f, bool)
        for fx in plan.fx:
            covered[fx.from_frame: fx.from_frame + fx.duration_frames] = True
        share = float(covered.mean()) if end_f else 0.0
        if share > FX_SHARE_MAX:
            found.append(Finding("effects_share", "warn", f"effects cover {share:.0%} of the runtime (seasoning: <= 50%)"))
        elif share > 0:
            found.append(Finding("effects_share", "info", f"effects cover {share:.0%} of the runtime"))
    return found


def check_spec(spec: dict) -> list[Finding]:
    """meaning-before-effect / one-clear-idea: a spec that uses a technique must say why it belongs to the subject."""
    found: list[Finding] = []
    premise = spec.get("premise") or {}
    techniques = spec.get("techniques") or [k for k in ("afterimage", "anchor", "chant", "mosaic") if k in json.dumps(spec)]
    if techniques and not premise.get("why"):
        found.append(Finding("premise", "fail", "the spec uses " + ", ".join(map(str, techniques)) +
                             " but premise.why does not say why it belongs to this subject"))
    for k in ("setup", "turn", "payoff"):
        if premise and not premise.get(k):
            found.append(Finding("premise", "warn", f"premise has no {k}"))
    return found


def find_plan(video: Path):
    """The plan beside a rendered edit: <job>/plan.json for job renders, or a sidecar <video>.plan.json."""
    from .edl import EditPlan
    cands = [video.with_suffix(".plan.json"), video.parent / "plan.json", video.parent.parent / "plan.json"]
    stem = video.stem.removesuffix("-preview")
    jobs = get_settings().work_dir / "jobs"
    cands += sorted(jobs.glob(f"*-{stem}/plan.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for cand in cands:
        if cand.exists():
            try:
                return EditPlan.model_validate_json(cand.read_text())
            except Exception:  # noqa: BLE001 (an old plan schema: check the video alone)
                return None
    return None


def check(video: Path, plan=None) -> list[Finding]:
    duration = _probe_duration(video)
    if plan is None:
        plan = find_plan(video)
    found = check_picture(video, duration, plan)
    found += check_audio(loudness_curve(video), drop_seconds(plan), plan)
    return found


def format_findings(video: Path, found: list[Finding]) -> str:
    order = {"fail": 0, "warn": 1, "info": 2}
    lines = [f"taste check: {video}"]
    for f in sorted(found, key=lambda f: (order[f.level], f.at or 0)):
        at = f" @ {f.at:.1f}s" if f.at is not None else ""
        lines.append(f"  {f.level.upper():4} {f.check:16}{at:>10}  {f.message}")
    fails = sum(f.level == "fail" for f in found)
    warns = sum(f.level == "warn" for f in found)
    lines.append(f"  -> {fails} fail, {warns} warn")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.taste", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest", help="read every rating source, recompute stats, list untagged items")
    sub.add_parser("report", help="write docs/TASTE.md")
    sub.add_parser("brief", help="print the director's taste block")
    c = sub.add_parser("check", help="measurable principles on finished edits")
    c.add_argument("videos", nargs="+", type=Path)
    c.add_argument("--plan", type=Path, default=None)
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("spec", help="premise check on a story / treatment spec")
    s.add_argument("spec", type=Path)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    if args.cmd == "ingest":
        ingest()
    elif args.cmd == "report":
        print(report())
    elif args.cmd == "brief":
        print(brief())
    elif args.cmd == "check":
        from .edl import EditPlan
        plan = EditPlan.model_validate_json(args.plan.read_text()) if args.plan else None
        for v in args.videos:
            found = check(v, plan)
            print(json.dumps([asdict(f) for f in found], indent=1) if args.json else format_findings(v, found))
    elif args.cmd == "spec":
        found = check_spec(json.loads(args.spec.read_text()))
        print(format_findings(args.spec, found))
    return 0


if __name__ == "__main__":
    sys.exit(main())

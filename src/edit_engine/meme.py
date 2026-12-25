"""Meme-sound re-caption edits: a known meme sound kept as it is, its words re-captioned for any subject.

The format (the user's reference, 2026-12-12, https://www.tiktok.com/t/ZPFL4RnLw/, tempest3.xpp, 127K in 2 days:
"a good example of a solid TikTok edit ... this isnt jsut chess this can work for a lot of things"). The sound is
the "what is your favourite thing to do in Minecraft? hm, good question. maybe kill little f*cking kids like you
with my diamonds" meme, beat and all. The edit never plays its own words: the captions say "CHESS??", "BEAT",
"IN THE WCC 3 TIMES??#!" in the meme's exact rhythm, so the joke is the old sound read as the subject's flex.
Captions sit in a black box and build up word by word; the swapped words and the meme's punch words are red. The
picture follows the sound's parts: the subject thinking under the question, still thinking on "hm, good question",
at their proudest on "maybe <verb> little f*cking kids", then the rival the joke is aimed at, crushed into red and
black a step deeper on every word. The beat hits and the receipts play (the scores, the KO, the trophy), with a red
or black-and-white crush frame or two.

Meme sounds are data: `src/edit_engine/meme_sounds/<name>.json` (measured word times, parts, punch words, drop)
with the audio in `assets/memesounds/`. A spec is a story spec (story.py) without `story` or `song`, plus `meme`:

    "meme": {
      "sound": "minecraft-favorite-thing",
      "swap": {"Minecraft?": "CHESS??", "kill": "BEAT", "with my diamonds.": "IN THE WCC 3 TIMES??#!"},
      "parts": {"question": [shot, ...], "think": [...], "flex": [...], "victim": [...]},
      "crush": {"montage:3": "mono", "montage:4": "red"}
    }

`swap` keys are runs of heard words (case and punctuation ignored); the run's time is shared by the new words in
proportion to their length. Each part's time (the template's part starts, the last ending on the drop) is split
evenly between its shots, which play muted; `montage` (the receipts) is cut on the sound's beats from its drop as
in any story. `crush` names payoff shots drawn fully crushed ("red" or "mono"); the victim part is crushed in red
step by step unless "victim_crush" is "none". The sound is copied into the project's music/ folder (so whole jobs
take it to the mini) and passes the song guard as the user's ask.

    python -m edit_engine.meme assets/X/story/NAME.json [--final] [--plan-only]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from .config import REPO_ROOT, get_settings
from .edl import ClipOverlay, EditPlan, TextOverlay, Word

FPS = 30
SOUNDS_DIR = Path(__file__).parent / "meme_sounds"
CRUSH_VERSION = 1
RED_BGR = (38, 30, 226)
ASKED = ("the user, 2026-12-12, on the meme-sound reference: 'a good example of a solid TikTok edit' ... 'this can "
         "work for a lot of things' (the meme sound is the format)")


class SoundWord(BaseModel):
    w: str
    t0: float
    t1: float


class SoundPart(BaseModel):
    name: str
    t0: float
    first_word: int
    why: str = ""


class MemeSound(BaseModel):
    name: str
    audio: str  # relative to the repo
    heard: str = ""
    words: list[SoundWord]
    parts: list[SoundPart]
    punch: list[int] = Field(default_factory=list)  # word indices that are red whatever the swap
    censor: dict[str, str] = Field(default_factory=dict)
    drop: float  # seconds: the beat / bass entry, where the receipts start
    bpm: float = 0.0
    end: float = 0.0
    payoff_beats: float = 0.0  # beats from the drop to the sound's end


class CaptionLook(BaseModel):
    font_family: str = "Oswald"
    color: str = "#ffffff"
    red: str = "#ff2626"
    box: str = "#000000"
    y: float = 0.74
    size: float = 0.0
    max_words: int = 5  # words in one box before a new one starts (also at a sentence end, a part or a colour)


class Meme(BaseModel):
    sound: str
    swap: dict[str, str] = Field(default_factory=dict)
    red: list[str] | None = None  # caption words in red; None = the swapped words + the sound's punch words
    parts: dict[str, list[dict]]
    crush: dict[str, Literal["red", "mono"]] = Field(default_factory=dict)  # "montage:i" -> look
    victim_crush: Literal["red", "mono", "none"] = "red"
    caption: CaptionLook = Field(default_factory=CaptionLook)


class CapWord(BaseModel):
    text: str
    t0: float
    t1: float
    red: bool
    part: int


def load_sound(name: str) -> MemeSound:
    p = SOUNDS_DIR / f"{name}.json"
    if not p.exists():
        have = ", ".join(sorted(q.stem for q in SOUNDS_DIR.glob("*.json")))
        raise ValueError(f"no meme sound {name!r} (have: {have})")
    return MemeSound.model_validate_json(p.read_text())


def _norm(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def part_of(sound: MemeSound, i: int) -> int:
    k = 0
    for j, p in enumerate(sound.parts):
        if i >= p.first_word:
            k = j
    return k


def recaption(sound: MemeSound, swap: dict[str, str], red: list[str] | None = None) -> list[CapWord]:
    """The caption words in the sound's timing: heard runs replaced by their swap, the run's time shared by the new
    words in proportion to their length; censored words starred."""
    heard = [_norm(w.w) for w in sound.words]
    runs: list[tuple[int, int, str]] = []
    for key, new in swap.items():
        k = [_norm(t) for t in key.split() if _norm(t)]
        hit = next((i for i in range(len(heard) - len(k) + 1) if heard[i:i + len(k)] == k), None)
        if hit is None or not k:
            raise ValueError(f"swap {key!r}: not heard in the sound ({sound.heard!r})")
        if any(a < hit + len(k) and hit < b for a, b, _ in runs):
            raise ValueError(f"swap {key!r} overlaps another swap")
        runs.append((hit, hit + len(k), new))
    runs.sort()
    red_set = {_norm(w) for w in red} if red is not None else None
    out: list[CapWord] = []
    i = 0
    while i < len(sound.words):
        run = next((r for r in runs if r[0] == i), None)
        if run is None:
            w = sound.words[i]
            text = w.w
            for bad, star in sound.censor.items():
                if _norm(text) == bad:
                    text = re.sub(bad, star, text, flags=re.I)
            is_red = (i in sound.punch) if red_set is None else _norm(text) in red_set or _norm(w.w) in red_set
            out.append(CapWord(text=text, t0=w.t0, t1=w.t1, red=is_red, part=part_of(sound, i)))
            i += 1
            continue
        a, b, new = run
        t0, t1 = sound.words[a].t0, sound.words[b - 1].t1
        toks = new.split()
        weights = np.array([max(2, len(t)) for t in toks], float)
        edges = t0 + np.concatenate([[0.0], np.cumsum(weights)]) / weights.sum() * (t1 - t0)
        for j, t in enumerate(toks):
            is_red = True if red_set is None else _norm(t) in red_set
            out.append(CapWord(text=t, t0=float(edges[j]), t1=float(edges[j + 1]), red=is_red, part=part_of(sound, a)))
        i = b
    return out


def caption_boxes(words: list[CapWord], max_words: int) -> list[list[CapWord]]:
    """Boxes that build up word by word; a new box at a part change, a colour change, after a sentence end or past
    max_words."""
    boxes: list[list[CapWord]] = []
    for w in words:
        cur = boxes[-1] if boxes else None
        if (cur is None or w.part != cur[-1].part or w.red != cur[-1].red or len(cur) >= max_words
                or cur[-1].text.rstrip("#!").endswith((".", "?"))):
            boxes.append([w])
        else:
            cur.append(w)
    return boxes


def caption_texts(words: list[CapWord], look: CaptionLook, s0: float, end_frame: int) -> list[TextOverlay]:
    """One caption overlay per box (black box, words cut on as heard, red boxes in the red), timeline frames."""
    out: list[TextOverlay] = []
    boxes = caption_boxes(words, look.max_words)
    for k, box in enumerate(boxes):
        a = round((box[0].t0 - s0) * FPS)
        b = round((boxes[k + 1][0].t0 - s0) * FPS) if k + 1 < len(boxes) else min(end_frame, round((box[-1].t1 - s0) * FPS) + 6)
        a = max(0, a)
        if b <= a:
            continue
        ws = [Word(text=w.text, frame=max(a, round((w.t0 - s0) * FPS)), emph=w.red) for w in box]
        out.append(TextOverlay(text=" ".join(w.text for w in box), from_frame=a, duration_frames=b - a,
                               preset="caption", words=ws, font_family=look.font_family, size=look.size,
                               color=look.red if box[0].red else look.color, weight=600, case="upper",
                               shadow="none", y=look.y, box=look.box, emphasis="none", max_words=len(box)))
    return out


def story_shots(sound: MemeSound, parts: dict[str, list[dict]]) -> list[dict]:
    """Story shots for the parts, each part's frames split evenly between its shots; the story ends on the drop."""
    names = [p.name for p in sound.parts]
    unknown = set(parts) - set(names)
    if unknown:
        raise ValueError(f"unknown parts {sorted(unknown)} (the sound has {names})")
    edges = [round(p.t0 * FPS) for p in sound.parts] + [round(sound.drop * FPS)]
    shots: list[dict] = []
    carry = 0  # frames of a part with no shots go to the previous part's last shot
    for j, p in enumerate(sound.parts):
        n = edges[j + 1] - edges[j]
        mine = parts.get(p.name) or []
        if not mine:
            if not shots:
                raise ValueError(f"part {p.name!r} needs a shot (the edit opens on it)")
            carry += n
            prev = shots[-1]
            prev["end"] = round(prev["start"] + (round((prev["end"] - prev["start"]) * FPS) + n) / FPS, 4)
            continue
        split = [n // len(mine) + (1 if i < n % len(mine) else 0) for i in range(len(mine))]
        for d, f in zip(mine, split, strict=True):
            sh = {k: v for k, v in d.items() if k not in ("end", "beats", "audio", "captions")}
            sh["end"] = round(float(d["start"]) + f / FPS, 4)
            sh["_part"] = p.name
            shots.append(sh)
    return shots


def crush_frame(img: np.ndarray, amount: float, mode: str) -> np.ndarray:
    """The rival crushed: a red tint that falls into a hard red-or-white / black threshold as `amount` rises."""
    import cv2

    if amount <= 0:
        return img
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    g = cv2.GaussianBlur(gray, (0, 0), 1.0)
    hi = np.array(RED_BGR if mode == "red" else (255, 255, 255), np.float32)
    thr = 0.30 + 0.28 * amount  # deeper = more of the frame goes black
    poster = np.where((g > thr)[..., None], hi, 0.0)
    base = img.astype(np.float32)
    if mode == "red":
        redmul = gray[..., None] * np.array([70, 60, 255], np.float32)
        tint = base * (1 - 0.6 * min(1.0, amount * 1.5)) + redmul * 0.6 * min(1.0, amount * 1.5)
    else:
        tint = np.repeat(gray[..., None] * 255.0, 3, axis=2)
    mix = float(np.clip((amount - 0.15) / 0.55, 0.0, 1.0))
    return np.clip(tint * (1 - mix) + poster * mix, 0, 255).astype(np.uint8)


def write_crushed(base: Path, out: Path, n: int, amounts: list[float], mode: str, size: tuple[int, int]) -> Path:
    from .media import require_binary
    from .window import _frames

    ow, oh = size
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    cmd = [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{ow}x{oh}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12",
           "-pix_fmt", "yuv420p", "-g", "15", "-movflags", "+faststart", str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for k, img in enumerate(_frames(base, n)):
            if img.shape[1] != ow or img.shape[0] != oh:
                import cv2

                img = cv2.resize(img, (ow, oh), interpolation=cv2.INTER_AREA)
            p.stdin.write(crush_frame(img, amounts[min(k, len(amounts) - 1)], mode).tobytes())
    finally:
        p.stdin.close()
    err = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError(f"crush encode failed: {err[-800:].decode(errors='replace')}")
    tmp.replace(out)
    return out


def apply_crush(plan: EditPlan, targets: list[tuple[int, str, list[int]]], cache: Path, scale: float) -> list[str]:
    """targets: (clip index, mode, timeline frames where the crush steps deeper; [] = fully crushed throughout).
    Each clip's planned proxy is crushed frame by frame and shown instead of it (ClipOverlay "replace")."""
    from .cliprender import _even, render_clip, render_key

    notes: list[str] = []
    size = (_even(plan.width * scale), _even(plan.height * scale))
    for i, mode, steps in targets:
        if not 0 <= i < len(plan.clips):
            notes.append(f"crush: no clip {i}")
            continue
        clip = plan.clips[i]
        if clip.source.overlay is not None:
            notes.append(f"crush: {clip.id} already has an overlay; skipped")
            continue
        n = clip.pre_roll + clip.duration_frames + clip.post_roll
        first = clip.from_frame - clip.pre_roll
        if steps:
            amounts = [0.18 + 0.82 * sum(1 for s in steps if s <= first + k) / len(steps) for k in range(n)]
        else:
            amounts = [1.0] * n
        key = hashlib.sha256(json.dumps([CRUSH_VERSION, render_key(clip, plan, *size), mode,
                                         [round(a, 3) for a in amounts]]).encode()).hexdigest()[:16]
        out = cache / "meme_crush" / f"{key}.mp4"
        if not out.exists():
            base = render_clip(clip, plan, cache / "meme_crush" / "base" / f"{key}.mp4", scale=scale,
                               cache_dir=cache / "proxies")
            write_crushed(base, out, n, amounts, mode, size)
        clip.source.overlay = ClipOverlay(path=str(out), start=clip.pre_roll / FPS,
                                          segment_id=f"crush:{clip.source.segment_id}", mode="replace", opacity=1.0)
        notes.append(f"crush: {clip.id} {mode}" + (f", {len(steps)} steps deeper on the words" if steps else ", full"))
    return notes


def build_spec(raw: dict, project: Path) -> tuple[dict, MemeSound, Meme, list[CapWord]]:
    """The story spec the meme spec stands for (story shots from the parts, the sound as the song)."""
    meme = Meme.model_validate(raw["meme"])
    sound = load_sound(meme.sound)
    words = recaption(sound, meme.swap, meme.red)
    src = (REPO_ROOT / sound.audio).resolve()
    dst = project / "music" / f"meme_{sound.name}{src.suffix}"
    if not src.exists() and not dst.exists():
        raise FileNotFoundError(f"meme sound audio missing: {src} (see {SOUNDS_DIR / (sound.name + '.json')} source)")
    if src.exists() and (not dst.exists() or dst.stat().st_size != src.stat().st_size):
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    spec = {k: v for k, v in raw.items() if k != "meme"}
    shots = story_shots(sound, meme.parts)
    spec["story"] = [{k: v for k, v in s.items() if not k.startswith("_")} for s in shots]
    song = dict(raw.get("song") or {})
    song.update(path=str(dst.relative_to(project)), drop=sound.drop, enter="under", end="as_cut")
    song.setdefault("fade_out", 0.3)
    song.setdefault("asked", ASKED)
    if sound.bpm:
        song.setdefault("bpm", sound.bpm)
        # a meme sound's beat after the drop is steady and short: a strict grid from the measured drop reaches the
        # sound's end (the tracker held at 152 ran out 1.2 s early and cut the last receipt)
        song.setdefault("grid", "strict")
    spec["song"] = song
    return spec, sound, meme, words


def montage_beats(spec: dict) -> float:
    d = float(spec.get("montage_beats", 2.0))
    return sum(float(s.get("beats") or d) for s in spec.get("montage", []))


def run(spec_path: Path, *, final: bool = False, plan_only: bool = False, scale: float = 0.5) -> Path:
    from .remake import render_plan_to
    from .story import StorySpec, build_plan

    s = get_settings()
    raw = json.loads(spec_path.read_text())
    project = spec_path.parent.parent if spec_path.parent.name == "story" else spec_path.parent
    spec_d, sound, meme, words = build_spec(raw, project)
    spec = StorySpec.model_validate(spec_d)
    job = s.work_dir / "jobs" / f"{time.strftime('%Y%m%d-%H%M%S')}-meme-{spec.name}"
    job.mkdir(parents=True, exist_ok=True)
    (job / "spec.json").write_text(json.dumps(raw, indent=1))
    (job / "story_spec.json").write_text(spec.model_dump_json(indent=1))
    plan = build_plan(spec, project, s.work_dir / "cache")
    notes = plan.meta.notes
    if sound.payoff_beats and montage_beats(spec_d) > sound.payoff_beats + 0.01:
        notes.append(f"meme: the receipts run {montage_beats(spec_d):g} beats, past the sound's {sound.payoff_beats:g} "
                     "after its drop (the end goes silent)")
    story_frames = sum(round((sh.end - sh.start) * FPS) for sh in spec.story)
    s0 = sound.drop - story_frames / FPS  # the sound's second at timeline frame 0 (story puts the drop on the cut)
    plan.texts = [t for t in plan.texts if t.from_frame >= story_frames]  # no spoken captions: the meme's own words
    # the meme sound IS the audio, its own bass is the drop: no reverse swell over it (introflow.flow_cut adds one
    # for a talking intro; the reference cuts hard on the bass). The push-in / settle stay.
    swells = [x for x in (plan.audio.mix.sfx if plan.audio.mix else []) if x.kind in ("reverse", "riser") and abs(x.at_frame - story_frames) <= 1]
    if swells:
        plan.audio.mix.sfx = [x for x in plan.audio.mix.sfx if x not in swells]
        notes.append("meme: no reverse swell on the drop (the sound's own bass is the hit)")
    caps = caption_texts(words, meme.caption, s0, story_frames)
    plan.texts.extend(caps)
    plan.texts.sort(key=lambda t: t.from_frame)
    notes.append(f"meme {sound.name}: '{' '.join(w.text for w in words)}' in {len(caps)} boxes "
                 f"({sum(w.red for w in words)} red words); sound from {s0:+.3f}s")
    targets: list[tuple[int, str, list[int]]] = []
    if meme.victim_crush != "none":
        vpart = next((j for j, p in enumerate(sound.parts) if p.name == "victim"), None)
        steps = [round((w.t0 - s0) * FPS) for w in words if w.part == vpart]
        for i, sh in enumerate(story_shots(sound, meme.parts)):
            if sh["_part"] == "victim":
                targets.append((i, meme.victim_crush, steps))
    for k, mode in meme.crush.items():
        part, _, idx = k.partition(":")
        targets.append((int(idx) + (len(spec.story) if part == "montage" else 0), mode, []))
    notes.extend(apply_crush(plan, targets, s.work_dir / "cache", 1.0 if final else scale))
    from .captiondesign import make_legible
    from .droplift import guard

    plan = make_legible(plan, s.work_dir / "cache")
    plan.meta.notes.extend(guard(plan, s.work_dir / "cache" / "audio"))
    from . import opening

    opening.warn(plan)  # nobody speaks and nothing is written in the first second
    (job / "plan.json").write_text(plan.model_dump_json(indent=1))
    print(f"plan: {plan.duration_frames / plan.fps:.2f}s, {len(plan.clips)} clips, {len(plan.texts)} texts -> {job}",
          flush=True)
    for n in plan.meta.notes:
        print(f"  note: {n}", flush=True)
    if plan_only:
        return job
    out = render_plan_to(plan, job / ("final" if final else "preview"), scale=1.0 if final else scale)
    dest_dir = s.output_dir / (project.name if final else "unreviewed")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (f"{spec.name}.mp4" if final else f"{spec.name}-preview.mp4")
    shutil.copy2(out, dest)
    print(f"output: {dest}", flush=True)
    (job / "result.json").write_text(json.dumps({"video": str(dest)}, indent=1))
    return job


def main() -> None:
    import sys

    from .remotejob import maybe_run_remote

    maybe_run_remote(sys.argv[1:], module="edit_engine.meme")  # whole job on the Mac mini when it answers
    ap = argparse.ArgumentParser(prog="python -m edit_engine.meme", description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--final", action="store_true", help="full 1080x1920 -> output/<project>/")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--scale", type=float, default=0.5)
    a = ap.parse_args()
    run(a.spec, final=a.final, plan_only=a.plan_only, scale=a.scale)


if __name__ == "__main__":
    main()

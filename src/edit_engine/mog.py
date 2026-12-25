"""Mogged edits: a story spec whose victims get a black "MOGGED" bar over their eyes, with a hit sound.

The format (user references 2026-11-28, assets/references/mogged/): photos or clips of people the subject
outclasses. On a hit a tight black bar with a red, bar-filling "MOGGED" pops onto the victim's eyes (no wipe),
about 2.6x the eye spacing wide and a quarter as tall, and holds to the cut. After the victims, a montage of the
one doing the mogging. bradpitt_fire (8.5M views): Brad Pitt beside DiCaprio, Cruise, Norton, Clooney, Depp,
each with the bar on the other man, then Brad alone. jalen.hub: the victim freezes grey with a red label, then
the mogger rises in.

A spec is a normal story spec (story.py) plus a `mog` list, which StorySpec ignores:

    "mog": [{"shot": "story:0", "at": 2.4, "face": "largest", "sfx": "boom"}, ...]

`shot` is "story:i" or "montage:i"; `at` is seconds into the shot (negative = from its end); `face` picks the
victim when several faces are in the frame: "largest", "left", "right", an index into the faces sorted left
to right, or [x, y] (source fractions: the face nearest that point). `eyes` [cx, cy, width] (source fractions)
places the bar by hand where no face is detected (a drawing).

A 9:16 window can't hold two people standing side by side in a landscape photo, and the screen is always
filled (user rule), so a story shot may carry `"pan": [[sec, x, y, zoom], ...]`: keyframes of the crop centre
(source fractions) at seconds into the shot. Start on the subject, whip to the victim just before the hit. The bar follows the face (YuNet eye landmarks every other frame) through the crop the renderer
draws (cliprender.fill_rects), so it stays on the eyes while the 9:16 window tracks.

    python -m edit_engine.mog assets/alpoge/story/alpoge-mogged.json [--final] [--plan-only]
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from .config import get_settings
from .edl import Clip, EditPlan, FxBox, FxEvent, SfxCue

BAR_WIDTH = 2.6  # x the distance between the eyes
BAR_HEIGHT = 0.27  # x the bar width
BAR_FACE = (0.95, 1.3)  # the bar's width stays within these multiples of the face box (eye landmarks can be off)
BAR_LOOK = {"color": "#050505", "grow": 0, "labelColor": "#d40d0d", "labelFont": "Montserrat",
            "labelWeight": 800, "labelSize": 0.78, "labelTracking": 0.02, "labelAlign": "center"}
STEP = 2  # output frames per bar position


class Mog(BaseModel):
    shot: str
    at: float = -0.7
    face: str | int | list[float] = "largest"
    label: str = "MOGGED"
    sfx: str = "boom"
    sfx_db: float = 0.0
    eyes: list[float] | None = None  # [cx, cy, bar width] in source fractions when no face is detected (drawings)


def _pick(faces: np.ndarray, sel, w: int = 1, h: int = 1) -> np.ndarray | None:
    if len(faces) == 0:
        return None
    if isinstance(sel, (list, tuple)):  # the face whose centre is nearest this point (source fractions)
        cx, cy = faces[:, 0] + faces[:, 2] / 2, faces[:, 1] + faces[:, 3] / 2
        return faces[int(np.argmin((cx / w - sel[0]) ** 2 + (cy / h - sel[1]) ** 2))]
    if sel == "largest":
        return faces[int(np.argmax(faces[:, 2] * faces[:, 3]))]
    order = faces[np.argsort(faces[:, 0])]
    if sel == "left":
        return order[0]
    if sel == "right":
        return order[-1]
    i = int(sel)
    return order[i] if -len(order) <= i < len(order) else None


def sel_in(sel, x0: int, y0: int, x1: int, y1: int, sw: int, sh: int):
    """A face selector in full-frame fractions -> the same point as fractions of the sub-image (x0, y0)-(x1, y1)."""
    if isinstance(sel, (list, tuple)):
        return [(sel[0] * sw - x0) / max(1, x1 - x0), (sel[1] * sh - y0) / max(1, y1 - y0)]
    return sel


def eye_bar(frame: np.ndarray, sel) -> tuple[float, float, float] | None:
    """(centre x, centre y, bar width) in source pixels for the chosen face's eyes, or None."""
    from .tracking import yunet_detector

    det = yunet_detector()
    if det is None:
        return None
    h, w = frame.shape[:2]
    s = min(1.0, 1280 / max(h, w))
    small = cv2.resize(frame, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else frame
    f = det(small)
    if len(f) == 0:
        return None
    f = np.asarray(f, dtype=np.float64)
    f[:, :14] /= s
    face = _pick(f, sel, w, h)
    if face is None:
        return None
    rx, ry, lx, ly = face[4:8]
    d = float(np.hypot(lx - rx, ly - ry))
    if d < 2:
        d = 0.38 * float(face[2])
    fw = float(face[2])
    bw = min(max(BAR_WIDTH * d, BAR_FACE[0] * fw), BAR_FACE[1] * fw)
    return (float(rx + lx) / 2, float(ry + ly) / 2, bw)


def bar_boxes(clip: Clip, hit: int, end: int, sel, W: int, H: int, label: str,
              eyes: list[float] | None = None) -> tuple[list[FxBox], int]:
    """Bar boxes (output fractions) from `hit` to `end` on `clip`, following the face; (boxes, frames found)."""
    from .cliprender import fill_rects

    src = clip.source
    cap = cv2.VideoCapture(src.path)
    sw, sh = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    boxes: list[FxBox] = []
    last = None
    found = 0
    for f in range(hit, end, STEP):
        t = src.start + (f - clip.from_frame) / 30.0 * clip.speed
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, img = cap.read()
        x, y, w, h = (float(np.asarray(v).ravel()[0]) for v in fill_rects(clip, sw, sh, W, H, np.array([t])))
        eb = None
        if ok and img is not None:  # look inside the crop the renderer draws (padded): small faces stay detectable
            x0, y0 = max(0, int(x - 0.15 * w)), max(0, int(y - 0.15 * h))
            x1, y1 = min(sw, int(x + 1.15 * w)), min(sh, int(y + 1.15 * h))
            eb = eye_bar(img[y0:y1, x0:x1], sel_in(sel, x0, y0, x1, y1, sw, sh))
            if eb is not None:
                eb = (eb[0] + x0, eb[1] + y0, eb[2])
            elif eyes is not None:
                eb = (eyes[0] * sw, eyes[1] * sh, eyes[2] * sw)
        if eb is not None:
            cx, cy, b = eb
            bw, bh = min(b / w, 1.0), min(BAR_HEIGHT * b / w * (W / H), 1.0)
            bx = min(max((cx - x) / w - bw / 2, 0.0), 1.0 - bw)  # kept inside the frame
            by = min(max((cy - y) / h - bh / 2, 0.0), 1.0 - bh)
            last = (bx, by, bw, bh)
            found += 1
        if last is not None:
            bx, by, bw, bh = last
            boxes.append(FxBox(from_frame=f, duration_frames=min(STEP, end - f), x=round(bx, 4), y=round(by, 4),
                               w=round(bw, 4), h=round(bh, 4), label=label))
    cap.release()
    if boxes and boxes[0].from_frame > hit:  # the face showed up late: the first position covers the start
        boxes[0] = boxes[0].model_copy(update={"duration_frames": boxes[0].duration_frames + boxes[0].from_frame - hit,
                                               "from_frame": hit})
    return boxes, found


def apply_pans(plan: EditPlan, shots: list[dict]) -> list[str]:
    """Story shots' `pan` keyframes -> their clips' crop tracks (source time)."""
    notes = []
    for i, sh in enumerate(shots):
        if not sh.get("pan") or i >= len(plan.clips):
            continue
        c = plan.clips[i]
        c.source.track = [[round(c.source.start + float(k[0]) * c.speed, 4), float(k[1]), float(k[2]),
                           float(k[3]) if len(k) > 3 else 1.0] for k in sh["pan"]]
        notes.append(f"pan {c.id}: {len(sh['pan'])} keyframes")
    return notes


def apply_mogs(plan: EditPlan, mogs: list[Mog], n_story: int) -> list[str]:
    notes = []
    for m in mogs:
        part, _, idx = m.shot.partition(":")
        i = int(idx) + (n_story if part == "montage" else 0)
        if not 0 <= i < len(plan.clips):
            notes.append(f"mog {m.shot}: no such clip")
            continue
        clip = plan.clips[i]
        end = clip.from_frame + clip.duration_frames
        off = round(m.at * 30)
        hit = clip.from_frame + off if off >= 0 else end + off
        hit = min(max(clip.from_frame, hit), end - 2)
        boxes, found = bar_boxes(clip, hit, end, m.face, plan.width, plan.height, m.label, m.eyes)
        if not boxes:
            notes.append(f"mog {m.shot} ({clip.source.segment_id}): no face found; no bar")
            continue
        plan.fx.append(FxEvent(kind="redact", from_frame=hit, duration_frames=end - hit, boxes=boxes,
                               params=dict(BAR_LOOK)))
        if m.sfx:
            plan.audio.mix.sfx.append(SfxCue(kind=m.sfx, at_frame=hit, gain_db=m.sfx_db))
        notes.append(f"mog {m.shot} ({clip.source.segment_id}): bar f{hit}-{end}, face in {found}/{len(boxes)} "
                     f"positions, {m.sfx or 'no sound'}")
    plan.fx.sort(key=lambda e: e.from_frame)
    plan.audio.mix.sfx.sort(key=lambda c: c.at_frame)
    return notes


def run(spec_path: Path, *, final: bool = False, plan_only: bool = False, scale: float = 0.5) -> Path:
    from .remake import render_plan_to
    from .story import StorySpec, build_plan

    s = get_settings()
    raw = json.loads(spec_path.read_text())
    spec = StorySpec.model_validate(raw)
    mogs = [Mog.model_validate(m) for m in raw.get("mog", [])]
    project = spec_path.parent.parent if spec_path.parent.name == "story" else spec_path.parent
    job = s.work_dir / "jobs" / f"{time.strftime('%Y%m%d-%H%M%S')}-mog-{spec.name}"
    job.mkdir(parents=True, exist_ok=True)
    (job / "spec.json").write_text(json.dumps(raw, indent=1))
    plan = build_plan(spec, project, s.work_dir / "cache")
    plan.meta.notes.extend(apply_pans(plan, raw.get("story", [])))
    plan.meta.notes.extend(apply_mogs(plan, mogs, len(spec.story)))
    from .captiondesign import make_legible

    plan = make_legible(plan, s.work_dir / "cache")  # plain captions that would not read on their shot change colour
    from .droplift import guard

    plan.meta.notes.extend(guard(plan, s.work_dir / "cache" / "audio"))  # the drop is the loudest moment
    from . import opening

    opening.warn(plan)  # nobody speaks and nothing is written in the first second
    (job / "plan.json").write_text(plan.model_dump_json(indent=1))
    print(f"plan: {plan.duration_frames / plan.fps:.2f}s, {len(plan.clips)} clips, {len(plan.fx)} bars -> {job}",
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
    return job


def main() -> None:
    import sys

    from .remotejob import maybe_run_remote

    maybe_run_remote(sys.argv[1:], module="edit_engine.mog")  # whole job on the Mac mini when it answers
    ap = argparse.ArgumentParser(prog="python -m edit_engine.mog", description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--final", action="store_true", help="full 1080x1920 -> output/<project>/")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--scale", type=float, default=0.5)
    a = ap.parse_args()
    run(a.spec, final=a.final, plan_only=a.plan_only, scale=a.scale)


if __name__ == "__main__":
    main()

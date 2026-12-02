"""Stray edge frames: one frame of the source's neighbouring shot at a clip's first or last frame.

prep.py cuts each clip with `-ss start` + fps=30, which shows the source frame whose display covers `start`: a start
0.01 s before the film's own cut opens on one frame of the previous shot (Mortal Kombat 179.69 vs a cut at 179.721,
Terminator 2's galleria 196.38 vs 196.4045, both found after their finals on 2026-11-30). Cut times here come from
ffmpeg pts (-copyts), not OpenCV frame stepping, which put that Mortal Kombat cut one frame early.

    .venv/bin/python tools/clip_edges.py plan work/jobs/J/plan.json            # before rendering: source frames
    .venv/bin/python tools/clip_edges.py render work/jobs/J/plan.json out.mp4  # after: the rendered clip edges

Both print candidates to look at by eye: fast motion, debris and muzzle flashes trip them too.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

import numpy as np

FPS = 30


def _frames(src: str, t0: float, n: int = 14) -> tuple[list[float], np.ndarray]:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{max(0.0, t0):.4f}", "-i", src, "-copyts", "-frames:v", str(n),
                        "-vf", "scale=64:36,format=gray,showinfo", "-f", "rawvideo", "-"], capture_output=True)
    ts = [float(x) for x in re.findall(rb"pts_time:([0-9.]+)", p.stderr)]
    fr = np.frombuffer(p.stdout, np.uint8).reshape(-1, 36, 64).astype(np.float32)
    return ts[:len(fr)], fr


def check_plan(plan_path: str) -> int:
    """Which source frame each clip's first and last output frames show, and whether it jumps to the next one inward
    far above the clip's own motion without the picture coming back (a flash comes back)."""
    plan = json.load(open(plan_path))
    bad = 0
    for c in plan["clips"]:
        s = c["source"]
        src, st, n = s["path"], s["start"], c["duration_frames"]
        sp = c.get("speed") or 1.0
        if "black_" in src or n < 3:
            continue
        tag = f'{c["id"]} {s["segment_id"]} f{c["from_frame"]}+{n}'
        for which, edge, step in (("FIRST", st, 1), ("LAST", st + (n - 1) * sp / FPS, -1)):
            ts, fr = _frames(src, edge - 0.25)
            if len(ts) < 6:
                continue
            i = max([k for k, x in enumerate(ts) if x <= edge + 1e-4], default=0)
            j = i + step
            if not (0 <= j < len(fr) and 0 <= j + step < len(fr)):
                continue
            jump = float(np.abs(fr[j] - fr[i]).mean())
            inner = float(np.abs(fr[j + step] - fr[j]).mean())
            back = float(np.abs(fr[j + step] - fr[i]).mean())
            if jump > max(12.0, 4 * max(inner, 1.0)) and back > 0.6 * jump:
                bad += 1
                fix = f"start at {ts[j]:.4f}" if step > 0 else f"end before {ts[j]:.4f}"
                print(f"{which:5} {tag}: shows {ts[i]:.4f}, then {ts[j]:.4f} jumps {jump:.1f} (inner {inner:.1f}): {fix}")
    print(f"clip_edges plan: {len(plan['clips'])} clips, {bad} candidate stray frame(s)")
    return bad


def check_render(plan_path: str, video: str) -> int:
    """A rendered clip whose first (last) frame differs from the next (previous) far more than the clip moves."""
    import cv2

    plan = json.load(open(plan_path))
    cap = cv2.VideoCapture(video)
    fr = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        fr.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32))

    def d(a: int, b: int) -> float:
        return float(np.abs(fr[a] - fr[b]).mean()) if 0 <= a < len(fr) and 0 <= b < len(fr) else 0.0

    bad = 0
    for c in plan["clips"]:
        s, n = c["from_frame"], c["duration_frames"]
        e = s + n - 1
        if n < 5:
            continue
        base = max(float(np.median([d(i, i + 1) for i in range(s + 1, e - 1)])), 1.5)
        tag = f'{c["id"]} {c["source"]["segment_id"]} f{s}-{e}'
        for which, a, b in (("FIRST", d(s, s + 1), d(s + 1, s + 2)), ("LAST", d(e - 1, e), d(e - 2, e - 1))):
            if a > 4 * base and a > 3 * max(b, 1.0):
                bad += 1
                print(f"{which:5} {tag}: edge difference {a:.1f}, next {b:.1f}, clip motion {base:.1f}")
    print(f"clip_edges render: {len(plan['clips'])} clips, {len(fr)} frames, {bad} candidate stray frame(s)")
    return bad


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "plan":
        check_plan(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "render":
        check_render(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)

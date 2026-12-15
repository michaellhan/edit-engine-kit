"""Red ranking edits: a ranked list told in two colours, crimson and black (the user's reference, 2026-12-15,
t4ctix "G20": "Another good edit, tell it to make ones in this style too").

The look: one crimson gradient, huge condensed black caps partly behind a black cut-out portrait that jumps between
a pure silhouette and a dark red lit face on the beat. Ours fills 9:16. Everything is a "rank" card (Cards.tsx) on a
black shot, so the cuts, the drop and the song come from the normal story job:

  group   the title behind all the portraits lined up (opens the edit; silhouettes, then lit)
  title   the title alone with a small line under it
  name    the entry's name behind its head, "5" / role above it
  number  the figure alone, pulsing, with its source under it in small type
  side    the portrait under the figure, silhouette / lit on alternate beats

assets/<project>/rank/<name>.json:
  {"name": "...", "title": "RICHEST\\nALIVE", "sub": "net worth, December 2026", "song": {story song block},
   "source": "Forbes, December 1, 2026", "entries": [{"name": "MUSK", "role": "Elon · Tesla, SpaceX",
   "value": "$890B", "portrait": "musk", "note": ""}, ...]}   # first to last as shown; ranks count down to 1
Portraits are photos in assets/<project>/portraits/<key>.jpg|png (free licence, SOURCES.json beside them;
erase.json = {"<key>": [[x0, y0, x1, y1], ...]} (or outlines x, y, x, y, ...) removes a neighbour who touches the subject;
keep.json, same shape, fills in a part of the subject the matte dropped).

    python -m edit_engine.redrank cutouts assets/X            # Vision matte -> assets/X/cut/<key>.png (macOS)
    python -m edit_engine.redrank spec assets/X/rank/N.json   # -> assets/X/story/N.json, then `edit-engine story`
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

FACE_PX = 330  # a face is this tall in its cut-out, so heads match from card to card...
MAX_FACE_PX = 620  # ...or bigger, when the photo cuts the shoulders off and that edge has to leave the frame
CUT_W = 1240  # wider than the frame: shoulders run off both edges
BODY_FACES = 3.5  # how far below the top of the face the body may run, in face heights


class Entry(BaseModel):
    name: str
    role: str = ""
    value: str
    portrait: str
    note: str = ""  # replaces the spec's source line under this entry's figure
    rank: str = ""  # "" = counted down to 1


class RankSpec(BaseModel):
    name: str
    topic: str = ""
    title: str
    sub: str = ""
    source: str
    song: dict
    entries: list[Entry] = Field(min_length=2, max_length=8)
    lead_beats: int = 8  # beats of group + title before the drop
    beats: tuple[int, int, int] = (4, 2, 4)  # name, number, side
    style: str = "cinematic"
    seed: int = 7


# ------------------------------------------------------------------------------------------------- cut-outs
def tone(bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """A photo as dark red ink: luminance stretched inside the subject, then mapped black -> deep red."""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    inside = g[alpha > 128]
    lo, hi = (np.percentile(inside, (4, 97)) if inside.size else (0.0, 255.0))
    v = np.clip((g - lo) / max(1.0, hi - lo), 0, 1)
    v = v * v * (3 - 2 * v)  # an S curve: crushed shadows, the face still reads
    return np.dstack([10 + 40 * v**1.6, 2 + 26 * v**1.8, 14 + 142 * v]).astype(np.uint8)


def fill_scale(alpha: np.ndarray, face: tuple[float, float, float, float]) -> float:
    """Pixels of cut-out per photo pixel: the normal face size, or larger so that a shoulder the photo's own edge
    cuts off ends outside the 1080 frame instead of in a straight vertical line inside it."""
    x, _, w, h = face
    k, cx = FACE_PX / h, x + w / 2
    for col, dist in ((alpha[:, 2], cx), (alpha[:, -3], alpha.shape[1] - cx)):
        if (col > 128).sum() > 0.3 * h:
            k = max(k, 552 / max(1.0, dist))
    return min(k, MAX_FACE_PX / h)


def frame_portrait(bgr: np.ndarray, alpha: np.ndarray, face: tuple[float, float, float, float]) -> np.ndarray:
    """Subject -> BGRA cut-out: the face centred, trimmed to the hair and cut square at the bottom."""
    x, y, w, h = face
    k = fill_scale(alpha, face)
    rows = np.where((alpha > 128).any(axis=1))[0]
    top = int(rows[0]) if rows.size else 0
    bottom = min(bgr.shape[0], int(y + BODY_FACES * h))
    cx = x + w / 2
    half = CUT_W / 2 / k
    m = np.float32([[k, 0, (half - cx) * k], [0, k, -top * k]])
    size = (CUT_W, max(2, int((bottom - top) * k)))
    rgba = np.dstack([tone(bgr, alpha), alpha])
    flags = cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC
    out = cv2.warpAffine(rgba, m, size, flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    out[..., 3] = cv2.GaussianBlur(out[..., 3], (0, 0), 1.0)
    return out


def main_subject(alpha: np.ndarray, face: tuple[float, float, float, float]) -> np.ndarray:
    """Only the matte piece the face belongs to (people behind the subject go)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats((alpha > 100).astype(np.uint8))
    if n <= 2:
        return alpha
    x, y, w, h = (int(v) for v in face)
    ids = lab[max(0, y):y + h, max(0, x):x + w]
    ids = ids[ids > 0]
    keep = int(np.bincount(ids).argmax()) if ids.size else 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    return np.where(cv2.dilate((lab == keep).astype(np.uint8), np.ones((7, 7))) > 0, alpha, 0).astype(np.uint8)


def _outline(area: list[float]) -> np.ndarray:
    """An erase area's corners: four numbers are a box, more are an outline's points."""
    if len(area) == 4:
        x0, y0, x1, y1 = area
        area = [x0, y0, x1, y0, x1, y1, x0, y1]
    return np.array(area, np.float32).reshape(-1, 2)


def cutout(photo: Path, out: Path, cache: Path, erase: list[list[float]] | None = None,
           keep: list[list[float]] | None = None) -> Path:
    """`erase`: areas (fractions of the photo) the matte must not keep, for a neighbour who touches the subject:
    a box [x0, y0, x1, y1] or an outline [x, y, x, y, x, y, ...]. `keep`: areas it dropped that belong to the
    subject (the handle of a bat held across the chest), filled back in from the photo."""
    from .matte import person_matte
    from .tracking import yunet_detector

    img = cv2.imread(str(photo))
    if img is None:
        raise ValueError(f"can't read {photo}")
    s = 1600 / max(img.shape[:2])
    img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    img = img[: img.shape[0] // 2 * 2, : img.shape[1] // 2 * 2]
    det = yunet_detector()
    faces = det(img) if det else np.zeros((0, 15))
    if not len(faces):
        raise ValueError(f"no face found in {photo.name}: pick another photo")
    def erased(f) -> bool:
        cx, cy = (f[0] + f[2] / 2) / img.shape[1], (f[1] + f[3] / 2) / img.shape[0]
        return any(cv2.pointPolygonTest(_outline(e), (float(cx), float(cy)), False) >= 0 for e in erase or [])

    face = tuple(float(v) for v in max([f for f in faces if not erased(f)], key=lambda f: f[2] * f[3])[:4])
    with tempfile.TemporaryDirectory() as td:  # the matte tool reads video
        png, vid = Path(td) / "p.png", cache / f"{photo.stem}-{photo.stat().st_size}.mp4"
        cv2.imwrite(str(png), img)
        vid.parent.mkdir(parents=True, exist_ok=True)
        if not vid.exists():
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(png), "-t", "0.2", "-r", "30",
                            "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(vid)], check=True)
    h, w = img.shape[:2]
    alpha = np.array(person_matte(vid, 0, 0.1, 30, "accurate", size=(w, h), cache_dir=cache)[0])
    for k in keep or []:
        cv2.fillPoly(alpha, [(_outline(k) * (w, h)).astype(np.int32)], 255, cv2.LINE_AA)
    for e in erase or []:
        cv2.fillPoly(alpha, [(_outline(e) * (w, h)).astype(np.int32)], 0, cv2.LINE_AA)
    out.parent.mkdir(parents=True, exist_ok=True)
    alpha = main_subject(alpha, face)
    cv2.imwrite(str(out), frame_portrait(img, alpha, face))
    fj = out.parent / "faces.json"  # how tall each face came out: the group picture evens them up
    faces_px = json.loads(fj.read_text()) if fj.exists() else {}
    faces_px[out.stem] = round(face[3] * fill_scale(alpha, face))
    fj.write_text(json.dumps(faces_px, indent=1))
    return out


# x centre, scale, top (fractions of the group canvas), shade; drawn back to front
GROUP_SPOTS = [(0.5, 1.0, 0.30, 1.0), (0.19, 0.78, 0.17, 0.8), (0.81, 0.78, 0.17, 0.8), (0.36, 0.62, 0.0, 0.62),
               (0.66, 0.62, 0.0, 0.62), (0.08, 0.55, 0.02, 0.5), (0.93, 0.55, 0.02, 0.5), (0.5, 0.5, -0.06, 0.45)]


GROUP_FACE_PX = 400  # a face scaled up to push its photo's edge out of frame comes back down to this


def group(cuts: list[np.ndarray], faces: list[int] | None = None, w: int = 1080, h: int = 1240) -> np.ndarray:
    """All portraits in one picture, best rank in front (cuts are first rank first; `faces` their face heights)."""
    cuts = [cv2.resize(c, None, fx=min(1.0, GROUP_FACE_PX / f), fy=min(1.0, GROUP_FACE_PX / f),
                       interpolation=cv2.INTER_AREA) for c, f in zip(cuts, faces or [FACE_PX] * len(cuts))]
    out = np.zeros((h, w, 4), np.float32)
    for cut, (cx, s, top, shade) in reversed(list(zip(cuts, GROUP_SPOTS))):
        c = cv2.resize(cut, None, fx=s, fy=s, interpolation=cv2.INTER_AREA).astype(np.float32)
        c[..., :3] *= shade
        y0, x0 = max(0, int(top * h)), int(cx * w - c.shape[1] / 2)
        if y0 + c.shape[0] < h:  # the body ends above the canvas: carry its last row down (dark cloth)
            c = np.concatenate([c, np.repeat(c[-1:], h - y0 - c.shape[0], axis=0)])
        sx0, sx1 = max(0, -x0), min(c.shape[1], w - x0)
        c = c[: h - y0, sx0:sx1]
        dst = out[y0:y0 + c.shape[0], x0 + sx0:x0 + sx1]
        a = c[..., 3:] / 255
        dst[..., :3] = c[..., :3] * a + dst[..., :3] * (1 - a)
        dst[..., 3:] = np.maximum(dst[..., 3:], c[..., 3:])
    return out.clip(0, 255).astype(np.uint8)


# ------------------------------------------------------------------------------------------------- the story spec
def _card(layout: str, beats: int, *, path: str = "", h: int = 0, lit: str = "1", **kw) -> dict:
    return {"kind": "rank", "path": path, "enter": "none", "exit": "none", **kw,
            "params": {"layout": layout, "beats": beats, "lit": lit, "imgH": h}}


def story_spec(spec: RankSpec, heights: dict[str, int], group_h: int, beat_s: float) -> dict:
    """The ranking as a story spec: group and title up to the drop, then every entry cut on the song's beats."""
    half = max(2, spec.lead_beats // 2)
    black = {"src": "@black", "start": 0.0}

    def lead(n: int, card: dict) -> dict:
        return {**black, "end": round(n * beat_s, 4), "cards": [card]}

    story = [lead(half, _card("group", half, path=f"cut/group-{spec.name}.png", h=group_h, lit="01", text=spec.title)),
             lead(spec.lead_beats - half, _card("title", spec.lead_beats - half, text=spec.title, sub=spec.sub))]
    nb, vb, sb = spec.beats
    montage = []
    n = len(spec.entries)
    for i, e in enumerate(spec.entries):
        path, h, src = f"cut/{e.portrait}.png", heights[e.portrait], e.note or spec.source
        rank = e.rank or str(n - i)
        last = i == n - 1
        for b, c in ((nb, _card("name", nb, path=path, h=h, lit="1101", text=e.name, sub=e.role, note=rank)),
                     (vb, _card("number", vb, text=e.value, sub=src)),
                     (sb + 2 * last, _card("side", sb + 2 * last, path=path, h=h, lit="0101", text=e.value, sub=src))):
            montage.append({**black, "beats": b, "cards": [c]})
    montage[0]["fx"] = "punch"  # no white flash: the format has two colours
    return {"name": spec.name, "topic": spec.topic or spec.name.replace("-", " "), "style": spec.style,
            "song": spec.song, "story": story, "montage": montage, "flash_every": 0, "seed": spec.seed,
            "notes": f"red ranking (edit_engine.redrank); figures: {spec.source}"}


def build(rank_path: Path) -> Path:
    project = rank_path.resolve().parent.parent
    spec = RankSpec.model_validate_json(rank_path.read_text())
    cuts = {e.portrait: cv2.imread(str(project / "cut" / f"{e.portrait}.png"), cv2.IMREAD_UNCHANGED)
            for e in spec.entries}
    missing = [k for k, v in cuts.items() if v is None]
    if missing:
        raise SystemExit(f"no cut-out for {', '.join(missing)}: run `redrank cutouts {project}` first")
    fj = project / "cut" / "faces.json"
    px = json.loads(fj.read_text()) if fj.exists() else {}
    order = [e.portrait for e in reversed(spec.entries)]
    g = group([cuts[k] for k in order], [px.get(k, FACE_PX) for k in order])
    cv2.imwrite(str(project / "cut" / f"group-{spec.name}.png"), g)
    bpm = spec.song.get("bpm")
    if not bpm:
        raise SystemExit("song.bpm is needed: the cards before the drop are counted in beats")
    d = story_spec(spec, {k: int(v.shape[0]) for k, v in cuts.items()}, g.shape[0], 60 / float(bpm))
    out = project / "story" / f"{spec.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="edit_engine.redrank", description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cutouts", help="photos -> dark red cut-outs")
    c.add_argument("project", type=Path)
    c.add_argument("keys", nargs="*")
    s = sub.add_parser("spec", help="ranking -> story spec")
    s.add_argument("rank", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "spec":
        print(build(a.rank))
        return
    from .config import get_settings

    ej = a.project / "portraits" / "erase.json"
    erase = json.loads(ej.read_text()) if ej.exists() else {}
    kj = a.project / "portraits" / "keep.json"
    keep = json.loads(kj.read_text()) if kj.exists() else {}
    for p in sorted((a.project / "portraits").glob("*")):
        if p.suffix.lower() in (".jpg", ".jpeg", ".png") and (not a.keys or p.stem in a.keys):
            try:
                print(cutout(p, a.project / "cut" / f"{p.stem}.png", get_settings().work_dir / "cache" / "redrank",
                             erase.get(p.stem), keep.get(p.stem)))
            except ValueError as e:
                print(f"SKIPPED {e}")


if __name__ == "__main__":
    main()

"""`edit-engine avant`: apply a concept to a finished edit (a create candidate or make job) and render it.

The base job is never modified. Its proxies are re-encoded once with a short GOP (cached in
work/cache/avant/regop) and hard-linked into a fresh job dir; treatments are cached by input identity in
work/cache/avant/treat, so iterating on a recipe only re-runs what changed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
from pathlib import Path

from ..config import get_settings
from ..edl import EditPlan
from .compile import apply_concept, concept_names, load_concept, music_features
from .treatments import regop, run_treatment

log = logging.getLogger(__name__)


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def find_plan(job: Path) -> Path:
    for name in ("plan.json", "props.json"):
        if (job / name).exists():
            return job / name
    cands = sorted((job / "candidates").glob("*/plan.json")) if (job / "candidates").is_dir() else []
    if cands:
        log.info("using candidate %s", cands[0].parent.name)
        return cands[0]
    raise FileNotFoundError(f"no plan.json / props.json in {job}")


def _file_key(p: Path) -> str:
    st = p.stat()
    return hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]


def proxy_height(plan: EditPlan, base_public: Path) -> int:
    """Height of the base job's first clip proxy (0 when missing)."""
    import subprocess

    if not plan.clips or not (base_public / plan.clips[0].src).exists():
        return 0
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height",
                          "-of", "csv=p=0", str(base_public / plan.clips[0].src)], capture_output=True, text=True)
    try:
        return int(out.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        return 0


def full_res_base(plan: EditPlan, base_public: Path, dst: Path, scale: float) -> Path:
    """The base job's proxies at the render's resolution. Create candidates are prepped at preview scale (0.5),
    and every avant render before 2026-11-28 18:30 upscaled those 540x960 proxies; re-prep when they are
    smaller than the output."""
    need = round(plan.height * scale)
    if proxy_height(plan, base_public) >= need - 2:
        return base_public
    from ..prep import prep_all

    full = dst / "base_public"
    log.info("base proxies are below %dp: re-prepping at scale %.2f", need, scale)
    prep_all(plan, full, scale=scale, cache_dir=get_settings().work_dir / "cache" / "proxies")
    return full


def stage(plan: EditPlan, base_public: Path, public: Path, cache: Path) -> None:
    """Short-GOP copies of every clip proxy + the audio into `public` (hard links into the cache)."""
    (public / "clips").mkdir(parents=True, exist_ok=True)
    for name in ("audio.wav", "audio.mix.json"):
        if (base_public / name).exists():
            _link(base_public / name, public / name)
    for c in plan.clips:
        src = base_public / c.src
        cached = cache / "regop" / f"{_file_key(src)}.mp4"
        if not cached.exists():
            cached.parent.mkdir(parents=True, exist_ok=True)
            regop(src, cached, plan.fps)
        c.src = f"clips/{c.id}.mp4"
        _link(cached, public / c.src)


def mute_audio(wav: Path, mutes: list[tuple[int, int]], fps: int) -> None:
    """Silence the music over timeline frame ranges (a 12 ms fade out, a 3 ms fade in so the return hits).
    The staged wav is a hard link into the base job, so it is replaced, never written in place."""
    import numpy as np
    import soundfile as sf

    y, sr = sf.read(str(wav), always_2d=True)
    g = np.ones(len(y), np.float32)
    fo, fi = int(0.012 * sr), int(0.003 * sr)
    for f0, f1 in mutes:
        s0, s1 = int(round(f0 / fps * sr)), int(round(f1 / fps * sr))
        g[max(0, s0 - fo):s0] = np.minimum(g[max(0, s0 - fo):s0], np.linspace(1, 0, s0 - max(0, s0 - fo)))
        g[s0:s1] = 0
        g[s1:s1 + fi] = np.minimum(g[s1:s1 + fi], np.linspace(0, 1, len(g[s1:s1 + fi])))
    out = (y * g[:, None]).astype(np.float32)
    tmp = wav.with_name(wav.stem + ".muted.wav")
    sf.write(str(tmp), out, sr, subtype="PCM_16")
    wav.unlink()
    tmp.rename(wav)


def run_avant(job: Path, concept: str, *, seed: int = 0, scale: float = 1.0, out: Path | None = None,
              render: bool = True, label: str = "") -> Path:
    settings = get_settings()
    plan_path = find_plan(job)
    plan = EditPlan.model_validate_json(plan_path.read_text())
    recipe = load_concept(concept)
    name = recipe.get("name", Path(concept).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = settings.work_dir / "jobs" / f"{stamp}-avant-{name}"
    public = dst / "public"
    cache = settings.work_dir / "cache" / "avant"
    t0 = time.time()
    stage(plan, full_res_base(plan, plan_path.parent / "public", dst, scale), public, cache)
    feats = music_features(public / "audio.wav", plan.duration_frames, plan.fps)
    ctx = apply_concept(plan, recipe, feats, seed=seed, public=public)
    if ctx.remix and plan.audio.mix is not None:  # the staged wav is a hard link into the base job: replace it
        from ..prep import prep_audio

        (public / plan.audio.src).unlink(missing_ok=True)
        prep_audio(plan, public)
    if ctx.mutes:
        mute_audio(public / plan.audio.src, ctx.mutes, plan.fps)
    for t in ctx.treatments:
        key = t.key(public / t.src)
        cached = cache / "treat" / f"{key}.mp4"
        if cached.exists():
            _link(cached, public / t.out)
        else:
            t1 = time.time()
            produced = run_treatment(t, public, plan.fps)
            cached.parent.mkdir(parents=True, exist_ok=True)
            _link(produced, cached)
            log.info("treatment %s %s -> %s (%.1fs)", t.kind, t.src, t.out, time.time() - t1)
    (dst / "plan.json").write_text(plan.model_dump_json(indent=1))
    (dst / "avant.json").write_text(json.dumps({
        "concept": recipe, "base": str(plan_path), "seed": seed, "drop": ctx.drop, "notes": ctx.notes,
        "treatments": [t.model_dump() for t in ctx.treatments],
    }, indent=1, ensure_ascii=False))
    log.info("avant %s staged in %s (%.1fs)", name, dst, time.time() - t0)
    if not render:
        return dst
    from ..render import render_plan

    base = label or plan_path.parent.name
    out = out or settings.output_dir / "avant" / f"{name}-{base}{'-preview' if scale < 1 else ''}.mp4"
    render_plan(plan, dst, out, scale=scale)
    log.info("rendered %s (%.1fs total)", out, time.time() - t0)
    return out


def describe() -> str:
    lines = []
    for n in concept_names():
        r = load_concept(n)
        lines.append(f"{n:22s} {r.get('title', '')}: {r.get('logline', '')}")
    return "\n".join(lines)

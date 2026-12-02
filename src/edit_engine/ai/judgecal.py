"""Judge calibration: how far can the pairwise judge be trusted, and which judge variant is best?

Known-answer pairs: a real edit against a copy made clearly worse in one way (audio off the beat, a frozen dead
spot, a blurred hook, a washed-out picture, a cut-off ending). Both go through the same re-encode, so the defect
is the only difference. A judge worth listening to prefers the original in both presentation orders. The user's
review-page favourites join as ground truth (favourite beats every other candidate of its job). Unlabelled real
pairs only measure order consistency.

    python -m edit_engine.ai.judgecal --base a.mp4 b.mp4 [--variants pair,noted,notes,scores]
        [--kinds offbeat,dead_spot,...] [--real x.mp4::y.mp4 ...] [--model gemini-4-argon]

-> work/judgecal/<stamp>/report.md + results.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .judge import (
    JUDGE_H,
    JUDGE_W,
    PairVerdict,
    WatchNotes,
    compare_by_notes,
    compare_pair,
    compare_pair_noted,
    score_total,
    watch_notes,
)

log = logging.getLogger(__name__)
KINDS = ("offbeat", "dead_spot", "weak_hook", "washed", "abrupt_end")
OFFBEAT_S = 0.233  # 7 frames: the picture's cuts land this much before the music's beats
DEAD_S = 1.5  # a frozen frame this long, 60% of the way in (the montage)
HOOK_S = 2.0  # the first seconds blurred and dimmed
CUT_END_S = 1.2  # the last seconds cut off (mid-phrase, no ring-out)
SCORE_MARGIN = 2.0  # "scores": a winner needs this many more points over the 7 dimensions


@dataclass
class Pair:
    a: str
    b: str
    truth: str | None  # "A" / "B" when known, None for unlabelled real pairs
    kind: str  # a KINDS entry, "user" or "real"
    base: str


def _label(path: Path) -> str:
    h = hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:6]
    tail = "-".join(p for p in path.parts[-4:-1] if p not in ("versions", "candidates"))
    return f"{re.sub(r'[^A-Za-z0-9]+', '-', tail)[-36:].strip('-')}-{h}"


def _encode(src: Path, out: Path, *, vf_extra: str = "", pre: list[str] | None = None, maps: list[str] | None = None,
            filter_complex: str | None = None, t: float | None = None) -> Path:
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    fit = (f"scale={JUDGE_W}:{JUDGE_H}:force_original_aspect_ratio=decrease:flags=lanczos,"
           f"pad={JUDGE_W}:{JUDGE_H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30")
    cmd = ["ffmpeg", "-v", "error", "-y", *(pre or ["-i", str(src)])]
    if filter_complex:
        cmd += ["-filter_complex", filter_complex.replace("FIT", fit)]
    else:
        cmd += ["-vf", fit + (f",{vf_extra}" if vf_extra else "")]
    cmd += maps or []
    if t is not None:
        cmd += ["-t", f"{t:.3f}"]
    tmp = out.with_suffix(".tmp.mp4")
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    tmp.replace(out)
    return out


def clean_copy(src: Path, out_dir: Path) -> Path:
    """The original through the same re-encode as its degraded copies (so encoding is not a difference)."""
    return _encode(src, out_dir / f"{_label(src)}-clean.mp4")


def degrade(src: Path, kind: str, out_dir: Path) -> Path:
    from ..media import probe_video

    dur = probe_video(src).duration
    out = out_dir / f"{_label(src)}-{kind}.mp4"
    if kind == "offbeat":  # audio 7 frames late: every cut now lands before its beat, lips out of sync
        return _encode(src, out, pre=["-i", str(src), "-itsoffset", f"{OFFBEAT_S}", "-i", str(src)],
                       maps=["-map", "0:v", "-map", "1:a?"], t=dur)
    if kind == "dead_spot":  # a frozen frame in the montage, audio running on
        t0 = round(dur * 0.6, 3)
        fc = (f"[0:v]FIT,split=2[x][y];[x]trim=0:{t0},setpts=PTS-STARTPTS,"
              f"tpad=stop_mode=clone:stop_duration={DEAD_S}[p];[y]trim=start={t0 + DEAD_S:.3f},"
              f"setpts=PTS-STARTPTS[q];[p][q]concat=n=2:v=1:a=0[v]")
        return _encode(src, out, filter_complex=fc, maps=["-map", "[v]", "-map", "0:a?"], t=dur)
    if kind == "weak_hook":  # the first seconds blurred and dim: nothing to stop the scroll
        return _encode(src, out, vf_extra=(f"gblur=sigma=30:enable='lt(t,{HOOK_S})',"
                                           f"eq=brightness=-0.3:saturation=0.2:enable='lt(t,{HOOK_S})'"))
    if kind == "washed":  # low contrast, lifted blacks, desaturated, soft
        return _encode(src, out, vf_extra="eq=contrast=0.7:brightness=0.08:saturation=0.5,gblur=sigma=1.5")
    if kind == "abrupt_end":  # the last 1.2 s cut off: stops mid-phrase
        return _encode(src, out, t=max(1.0, dur - CUT_END_S))
    raise ValueError(f"unknown degradation {kind!r}")


def known_pairs(bases: list[Path], kinds: list[str], out_dir: Path) -> list[Pair]:
    """Each base vs each degradation; the original is A in the caller's order (both orders are judged)."""
    pairs = []
    for b in bases:
        clean = clean_copy(b, out_dir)
        for k in kinds:
            pairs.append(Pair(a=str(clean), b=str(degrade(b, k, out_dir)), truth="A", kind=k, base=_label(b)))
    return pairs


def user_pairs(work_dir: Path) -> list[Pair]:
    """The user's review-page favourites: the favourite beats every other candidate of its job."""
    from ..create import _best_version_dir
    from ..review import latest_favourite

    pairs = []
    for fb in sorted(work_dir.glob("jobs/*/feedback.json")):
        fav = latest_favourite(fb.parent)
        cands = sorted((fb.parent / "candidates").glob("*/"))
        favdir = next((c for c in cands if fav and (c.name == fav or c.name.startswith(fav))), None)
        if favdir is None:
            continue

        def video(c: Path) -> Path | None:
            v = _best_version_dir(c) / "preview.mp4"
            return v if v.exists() else None

        fv = video(favdir)
        for c in cands:
            ov = video(c)
            if c != favdir and fv and ov:
                pairs.append(Pair(a=str(fv), b=str(ov), truth="A", kind="user", base=fb.parent.name))
    return pairs


def _decide(w1: str, w2: str) -> str:
    """w1, w2: each order's winner in the caller's labels. Same rule as judge.compare_both_orders."""
    if w1 == w2:
        return w1
    return "split" if "tie" not in (w1, w2) else "tie"


SWAP = {"A": "B", "B": "A", "tie": "tie"}


def judge_pairs(variant: str, client, pairs: list[Pair], topic: str, workers: int = 4) -> list[dict]:
    """Both orders of every pair under one judge variant -> one record per pair (winners in the caller's labels)."""
    notes: dict[str, WatchNotes] = {}
    if variant in ("notes", "scores"):
        vids = sorted({p.a for p in pairs} | {p.b for p in pairs})
        with ThreadPoolExecutor(workers) as ex:
            got_notes = list(ex.map(lambda v: _safe(lambda: watch_notes(client, Path(v), topic)), vids))
            for v, n in zip(vids, got_notes, strict=True):
                if n is not None:
                    notes[v] = n

    def one(a: str, b: str) -> PairVerdict | str | None:
        if variant == "pair":
            return compare_pair(client, Path(a), Path(b), topic)
        if variant == "noted":
            return compare_pair_noted(client, Path(a), Path(b), topic)
        if a not in notes or b not in notes:
            return None
        if variant == "notes":
            return compare_by_notes(client, notes[a], notes[b], topic)
        d = score_total(notes[a]) - score_total(notes[b])  # "scores": order-free by construction
        return "A" if d >= SCORE_MARGIN else "B" if d <= -SCORE_MARGIN else "tie"

    jobs = [(i, o) for i in range(len(pairs)) for o in (0, 1)]

    def run(job):
        i, o = job
        p = pairs[i]
        return job, _safe(lambda: one(p.a, p.b) if o == 0 else one(p.b, p.a))

    with ThreadPoolExecutor(workers) as ex:
        got = dict(ex.map(run, jobs))
    out = []
    for i, p in enumerate(pairs):
        v1, v2 = got[(i, 0)], got[(i, 1)]
        if v1 is None or v2 is None:
            out.append({**asdict(p), "variant": variant, "error": True})
            continue
        w1 = v1 if isinstance(v1, str) else v1.winner
        w2 = SWAP[v2 if isinstance(v2, str) else v2.winner]
        rec = {**asdict(p), "variant": variant, "order1": w1, "order2": w2, "decision": _decide(w1, w2)}
        if isinstance(v1, PairVerdict):
            rec.update(margin1=v1.margin, margin2=v2.margin, reason1=v1.reason[:400], reason2=v2.reason[:400])
        if variant in ("notes", "scores"):
            rec.update(score_a=score_total(notes[p.a]), score_b=score_total(notes[p.b]))
        out.append(rec)
    return out


def _safe(fn):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - one failed call is a missing data point, not a failed run
        log.warning("judge call failed: %s", exc)
        return None


def metrics(recs: list[dict]) -> dict:
    ok = [r for r in recs if not r.get("error")]
    lab = [r for r in ok if r["truth"]]
    unl = [r for r in ok if not r["truth"]]
    singles = [(r[o], r["truth"]) for r in lab for o in ("order1", "order2")]
    # position: in order1 the caller's A is shown first, in order2 the caller's B is
    shown_first = [r["order1"] == "A" for r in ok if r["order1"] != "tie"] + \
                  [r["order2"] == "B" for r in ok if r["order2"] != "tie"]
    m = {
        "pairs": len(recs), "errors": len(recs) - len(ok), "labelled": len(lab),
        "single_order_accuracy": _frac(sum(w == t for w, t in singles), len(singles)),
        "decided_correct": _frac(sum(r["decision"] == r["truth"] for r in lab), len(lab)),
        "decided_wrong": _frac(sum(r["decision"] == SWAP[r["truth"]] for r in lab), len(lab)),
        "split": _frac(sum(r["decision"] == "split" for r in ok), len(ok)),
        "picked_first_shown": _frac(sum(shown_first), len(shown_first)),
        "unlabelled_consistent": _frac(sum(r["decision"] in ("A", "B") for r in unl), len(unl)),
    }
    kinds = sorted({r["kind"] for r in lab})
    m["by_kind"] = {k: _frac(sum(r["decision"] == r["truth"] for r in lab if r["kind"] == k),
                             sum(r["kind"] == k for r in lab)) for k in kinds}
    return m


def _frac(n: int, d: int) -> float | None:
    return round(n / d, 3) if d else None


def report(results: dict[str, list[dict]], out: Path, usage: dict) -> Path:
    lines = ["# Judge calibration", "",
             "Known-answer pairs: original vs a copy degraded one way; the original should win both orders.",
             "`decided` uses the production rule (a winner only when both orders agree).", "",
             "| variant | labelled | decided correct | decided WRONG | split | single-order acc | picked 1st shown | "
             "real pairs consistent |", "|---|---|---|---|---|---|---|---|"]
    for v, recs in results.items():
        m = metrics(recs)
        lines.append(f"| {v} | {m['labelled']} | {m['decided_correct']} | {m['decided_wrong']} | {m['split']} | "
                     f"{m['single_order_accuracy']} | {m['picked_first_shown']} | {m['unlabelled_consistent']} |")
    lines += ["", "## Decided correct by kind", "", "| variant | " + " | ".join(KINDS + ("user",)) + " |",
              "|---" * (len(KINDS) + 2) + "|"]
    for v, recs in results.items():
        bk = metrics(recs)["by_kind"]
        lines.append(f"| {v} | " + " | ".join(str(bk.get(k, "-")) for k in KINDS + ("user",)) + " |")
    lines += ["", "## Pairs", ""]
    for v, recs in results.items():
        for r in recs:
            if r.get("error"):
                lines.append(f"- {v} {r['kind']} {r['base']}: error")
                continue
            lines.append(f"- {v} {r['kind']} {r['base']}: truth {r['truth']} -> {r['order1']}/{r['order2']} = "
                         f"**{r['decision']}**" + (f" (scores {r['score_a']:.0f} vs {r['score_b']:.0f})"
                                                   if "score_a" in r else ""))
    lines += ["", f"Gemini usage: {usage}"]
    path = out / "report.md"
    path.write_text("\n".join(lines) + "\n")
    return path


def main(argv: list[str] | None = None) -> int:
    from ..config import get_settings
    from .gemini import make_client

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", nargs="*", default=[], help="real edits to degrade (known-answer pairs)")
    ap.add_argument("--kinds", default=",".join(KINDS))
    ap.add_argument("--real", nargs="*", default=[], help="unlabelled pairs a.mp4::b.mp4 (order consistency only)")
    ap.add_argument("--variants", default="pair,noted,notes,scores")
    ap.add_argument("--model", default=None, help="critic model for this run (default GEMINI_CRITIC_MODEL)")
    ap.add_argument("--topic", default="Palantir")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-calls", type=int, default=200)
    ap.add_argument("--no-user", action="store_true", help="leave out the user's review-page favourites")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if args.model:
        os.environ["GEMINI_CRITIC_MODEL"] = args.model
    s = get_settings()
    out = s.work_dir / "judgecal" / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    media = s.work_dir / "judgecal" / "media"
    kinds = [k for k in args.kinds.split(",") if k]
    pairs = known_pairs([Path(b) for b in args.base], kinds, media)
    if not args.no_user:
        pairs += user_pairs(s.work_dir)
    for spec in args.real:
        a, b = spec.split("::")
        pairs.append(Pair(a=a, b=b, truth=None, kind="real", base=f"{_label(Path(a))} vs {_label(Path(b))}"))
    client = make_client(max_calls=args.max_calls)
    model = client.models.get("critic") if hasattr(client, "models") else args.model
    results: dict[str, list[dict]] = {}
    for v in [v for v in args.variants.split(",") if v]:
        results[v] = judge_pairs(v, client, pairs, args.topic, args.workers)
        (out / "results.json").write_text(json.dumps({"model": model, "results": results}, indent=1))
        print(v, json.dumps(metrics(results[v])), flush=True)
    path = report(results, out, client.usage.to_dict())
    print(f"report: {path}  (model {model})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

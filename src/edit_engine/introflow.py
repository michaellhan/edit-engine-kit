"""The talking intro and the cut into the edit, by two of the user's standing rules (user_rules.json):

- song-from-the-very-start: "Start the edit's song at the very beginning, under the talking intro clip (quiet
  under the voice), not halfway through the speech." The Bond note: the song sat under the speech from frame 0,
  but its first 6 s are 13 dB quieter than the rest, so under the duck it was first HEARD when its beat came in,
  4 s into the talking clip. bed_lift() raises a quiet opening toward the song's own level, so it is heard from
  the first frame. lead_fill() loops the song's opening bars when its stretch before the drop is shorter than the
  intro, so the song still starts on frame 0 instead of partway into the speech.
- intro-flows-into-edit: "Make the cut from the intro clip into the edit smooth and motivated, never abrupt:
  carry the song, a sound or a motion across the cut." flow_cut(): a reverse swell rises into the cut, the
  intro's last beat pushes in on the speaker and the edit's first shot settles out of that push, so the motion
  carries across a cut that stays hard (the references and the judge prefer a hard cut to transition FX).

Used by story (and mog, which builds on it), remake and create's compiler. Timing stays deterministic: every
value comes from measured song levels and beats, quantised to frames here.

2026-11-30, the same notes again on ~15 edits that all had flow_cut ("again need better transition from intro clip
to rest for all edits", "music should start at very start so better transition from intro clip"). Measured on
their mixes: with the specs' -18 dB duck the song sat 17-20 dB under the voice (unheard: "start the music
earlier" on edits whose song did play from frame 0), then stepped up 19-25 dB on the drop, and the source's crowd /
room tone ran to the cut and was chopped by the drop. The intros the user liked (Neville, Hamilton, Paul Atreides,
the AoT remakes) ended on an isolated voice with the song heard under it (-14..-16 dB, a 12-14 dB step). So:
- bed_level(): every duck that would bury the song is made shallower, measured, until the song sits BED_TARGET_DB
  under the voice (never deeper than the spec asked; silence under speech stays silence).
- clean_handovers(): a talking piece that hands over to the song (the intro's last line before the drop, a line
  mid-edit) crossfades from its source audio to its isolated voice over its last ~2 beats
  (DialoguePiece.clean_out_frames, mixer._clean_edges), so the room recedes and the last word lands clean, with
  only the song carrying across the cut.
- settle_end(): "intro clip last bit cut off fix this issue across all edits never cut off ending of intros some
  silence is fine" (gladiator, 2026-11-30): the intro's last word gets LAND_SETTLE_S after its measured decay
  before the cut; the source audio stops before the next word, the picture runs on.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from .edl import Clip, Keyframe, MusicAutomation, MusicPiece, SfxCue, Track

ENV_SR = 16000
HOP_S = 0.05  # loudness envelope resolution
LEVEL_WIN_S = 1.0  # a bed level is measured over this much song (shorter windows pump with every kick)
STEP_F = 8  # lift automation steps (frames)
SILENT_DB = -50.0  # quieter than this is silence: never lifted (it would only raise noise)
BED_BELOW_DB = 4.0  # under the intro the bed may sit this far under the song's body level before it is lifted
BED_LIFT_MAX_DB = 12.0
LIFT_FREE_S = 1.5  # the last stretch before the cut keeps the song's own dynamics (a quiet bar before a drop)
LIFT_RAMP_S = 1.5  # ... reached by easing the lift out over this long before it

FLOW_PUSH = 1.08  # the intro's last beat pushes in to this scale; the edit's first shot settles back from it
FLOW_PUSH_F = (8, 24)
FLOW_SETTLE_F = (6, 12)
FLOW_SWELL_DB = -4.0
LOOP_MAX = 64

BED_TARGET_DB = -12.0  # the song under speech sits this far under the voice (integrated LUFS); flagged: -17..-20
BED_MIN_RAISE_DB = 1.0  # a duck within this of its target is left as written
BED_SILENT_LUFS = -50.0  # music quieter than this under a piece is a chosen silence: never raised
CLEAN_OUT_BEATS = 2.0  # the source's room recedes under the intro's last 2 beats ...
CLEAN_OUT_S = (0.6, 1.4)  # ... held to this range (seconds)
CLEAN_IN_S = 0.3  # a talking piece entering mid-edit brings its room in over this long
LAND_SETTLE_S = 0.4  # after the intro's last word has decayed, this long before the cut (never cut it off)
LAND_GUARD_S = 0.03  # the source audio stops this far before the next word's measured onset


@lru_cache(maxsize=8)
def _power_cached(path: str, mtime: float) -> np.ndarray:
    from .mixer import decode

    x = decode(path, sr=ENV_SR, channels=1)[:, 0]
    hop = int(HOP_S * ENV_SR)
    n = len(x) // hop
    return (x[: n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(1)


def power(path: str | Path) -> np.ndarray:
    """Mean power per HOP_S of the file's audio (cached per path + mtime)."""
    p = Path(path)
    return _power_cached(str(p), p.stat().st_mtime)


def level_db(pw: np.ndarray, t0: float, t1: float) -> float:
    a, b = max(0, int(t0 / HOP_S)), max(0, int(math.ceil(t1 / HOP_S)))
    seg = pw[a:b]
    return float(10 * np.log10(seg.mean() + 1e-12)) if len(seg) else -120.0


def body_db(pw: np.ndarray) -> float:
    """The song's typical level: the 60th percentile of its 1 s levels, silence left out."""
    k = max(1, int(LEVEL_WIN_S / HOP_S))
    n = len(pw) // k
    if n == 0:
        return -120.0
    lv = 10 * np.log10(pw[: n * k].reshape(n, k).mean(1) + 1e-12)
    lv = lv[lv > SILENT_DB]
    return float(np.percentile(lv, 60)) if len(lv) else -120.0


def _song_time(pieces: list[MusicPiece], frame: int, fps: int) -> tuple[MusicPiece, float] | None:
    for p in pieces:
        n = round((p.src_end - p.src_start) * fps)
        if p.at_frame <= frame < p.at_frame + n:
            return p, p.src_start + (frame - p.at_frame) / fps
    return None


def bed_lift(pieces: list[MusicPiece], f0: int, f1: int, fps: int) -> list[MusicAutomation]:
    """Gain automation over [f0, f1) (the talking intro; f1 = the cut into the edit) that lifts the stretches of
    the song under it that sit more than BED_BELOW_DB under the song's body level, by at most BED_LIFT_MAX_DB, so
    the song is heard (quiet, under the duck) from the first frame rather than first heard when its beat comes in.
    Silence stays silent, and the last LIFT_FREE_S before the cut keeps the song's own dynamics. Levels are
    measured over LEVEL_WIN_S, the lift is smoothed and stepped in whole dB every STEP_F frames."""
    if f1 - f0 < STEP_F * 2 or not pieces:
        return []
    starts = list(range(f0, f1, STEP_F))
    lifts = []
    bodies: dict[str, float] = {}
    for f in starts:
        hit = _song_time(pieces, min(f + STEP_F // 2, f1 - 1), fps)
        if hit is None:
            lifts.append(0.0)
            continue
        p, t = hit
        pw = power(p.path)
        if p.path not in bodies:
            bodies[p.path] = body_db(pw)
        lv = level_db(pw, t - LEVEL_WIN_S / 2, t + LEVEL_WIN_S / 2)
        lifts.append(0.0 if lv <= SILENT_DB else float(np.clip(bodies[p.path] - BED_BELOW_DB - lv, 0, BED_LIFT_MAX_DB)))
    raw = np.array(lifts)
    arr = raw
    if len(arr) >= 3:  # smooth (a lift that glides, never pumps), never more than a step needs (the beat coming in)
        arr = np.minimum(np.convolve(np.pad(raw, 1, mode="edge"), np.ones(3) / 3, mode="valid"), raw)
    out: list[MusicAutomation] = []
    for i, f in enumerate(starts):
        e = min(f + STEP_F, f1)
        taper = float(np.clip(((f1 - e) / fps - LIFT_FREE_S) / LIFT_RAMP_S, 0.0, 1.0))  # at the step's end
        g = float(round(arr[i] * taper))
        if g <= 0:
            continue
        if out and out[-1].to_frame == f and out[-1].gain_db == g:
            out[-1].to_frame = e
        else:
            out.append(MusicAutomation(from_frame=f, to_frame=e, gain_db=g))
    return out


def bar_seconds(beats: list[float], at: float, tempo: float) -> float:
    """Length of one 4-beat bar near song time `at` (median beat spacing there; tempo as a fallback)."""
    near = [b for b in beats if at - 0.05 <= b <= at + 8.0]
    if len(near) >= 3:
        return 4 * float(np.median(np.diff(near)))
    return 4 * 60.0 / max(tempo, 1.0)


LEAD_SILENCE_S = 0.25  # a song opening with more digital silence than this has it skipped at the edit's start


def audible_start(path: str | Path) -> float:
    """Song time (s) where the file's sound begins: the first HOP_S whose level is above SILENT_DB. Downloaded
    songs often open with seconds of digital silence (return_of_the_mack: 4.1 s at -92 dB)."""
    pw = power(path)
    loud = np.nonzero(10 * np.log10(pw + 1e-12) > SILENT_DB)[0]
    return float(loud[0] * HOP_S) if len(loud) else 0.0


def skip_lead_silence(main: MusicPiece, beats: list[float], tempo: float, fps: int,
                      ) -> tuple[list[MusicPiece], MusicPiece, float]:
    """The song piece starts inside the file's leading silence, so the edit opens on seconds of nothing
    (tiger-2019-masters-return-of-the-mack, 2026-11-30: "audio at start broken", 4 s of silence before the song).
    Start the song where it is audible and loop its first bars back to the piece's frame (lead_fill), so the
    song-to-timeline mapping (and the drop's frame) is unchanged. Returns (loop copies, main, silence skipped s);
    nothing to do: ([], main, 0.0)."""
    try:
        t_aud = audible_start(main.path)
    except Exception:  # noqa: BLE001 - an undecodable song is the mixer's error to report, not this pass's
        return [], main, 0.0
    if main.src_start >= t_aud - LEAD_SILENCE_S or t_aud >= main.src_end - 1.0:
        return [], main, 0.0
    gap = math.ceil(round((t_aud - main.src_start) * fps, 6))
    later = main.model_copy(update={"src_start": round(main.src_start + gap / fps, 6),
                                    "at_frame": main.at_frame + gap, "fade_in_frames": 0})
    loops, main2 = lead_fill(later, main.at_frame, [b for b in beats if b >= t_aud - 1e-6], tempo, fps)
    if not loops:
        return [], main, 0.0
    return loops, main2, round(t_aud - main.src_start, 2)


def lead_fill(main: MusicPiece, start_frame: int, beats: list[float], tempo: float, fps: int,
              bars: int = 2) -> tuple[list[MusicPiece], MusicPiece]:
    """The song can only begin `main.at_frame - start_frame` frames into the intro (its stretch before the drop
    is shorter than the intro). Loop its opening `bars` bars (from its first beat b0) under the gap so it is
    there from `start_frame`, seamlessly: the copies end exactly where `main`, trimmed to start at b0 (on a whole
    frame, its song-to-timeline mapping unchanged, so the drop still lands on its frame), plays b0 onward.
    Returns (loop copies, trimmed main). Nothing to do: ([], main)."""
    if main.at_frame - start_frame < 2:
        return [], main
    b0 = next((b for b in beats if b >= main.src_start - 1e-6), None)
    if b0 is None or b0 >= main.src_end - 0.5:
        return [], main
    t_zero = main.at_frame / fps - main.src_start  # timeline seconds of song time 0
    at_new = math.ceil(round((t_zero + b0) * fps, 6))
    src_new = main.src_start + (at_new - main.at_frame) / fps  # >= b0, < b0 + 1 frame
    main2 = main.model_copy(update={"at_frame": at_new, "src_start": round(src_new, 6), "fade_in_frames": 0})
    loop = bar_seconds(beats, b0, tempo) * bars
    delta = src_new - b0
    copies: list[MusicPiece] = []
    end = at_new / fps  # the next copy (or main) starts here, in timeline seconds
    nxt_start = at_new
    for _ in range(LOOP_MAX):
        if end <= start_frame / fps + 1e-6:
            break
        s_exact = end - loop
        if s_exact <= start_frame / fps:
            at = start_frame
            src0 = b0 + delta + (start_frame / fps - s_exact)
        else:
            at = math.ceil(round(s_exact * fps, 6))
            src0 = b0 + delta + (at / fps - s_exact)
        # runs on (past its loop end, into the song's continuation) to meet the next piece's whole frame
        src1 = b0 + loop + delta + (nxt_start / fps - end)
        if src1 - src0 > 1e-3:
            copies.append(MusicPiece(path=main.path, src_start=round(src0, 6), src_end=round(src1, 6), at_frame=at,
                                     gain_db=main.gain_db, treatment=main.treatment, fade_in_frames=0,
                                     fade_out_frames=0))
        end, nxt_start = s_exact, at
    copies.reverse()
    if copies:
        copies[0].fade_in_frames = min(6, max(0, round((copies[0].src_end - copies[0].src_start) * fps) // 2))
    return copies, main2


def flow_cut(clips: list[Clip], tracks: list[Track], sfx: list[SfxCue], cut: int, fps: int, beat_s: float,
             *, push: bool = True, swell: bool = True) -> list[str]:
    """The intro -> edit cut at timeline frame `cut`, made to flow (user rule intro-flows-into-edit): the intro's
    last beat pushes in (1 -> FLOW_PUSH, easing in), the edit's first shot starts at FLOW_PUSH and settles to 1
    (easing out) so the motion carries across the cut, and a reverse swell rises into it (unless a riser or
    reverse already ends there). Clips that already move (a scale track over those frames) are left alone.
    Returns notes."""
    notes: list[str] = []
    beat_f = beat_s * fps
    before = next((c for c in clips if c.from_frame + c.duration_frames == cut), None)
    after = next((c for c in clips if c.from_frame == cut), None)

    def moving(c: Clip, a: int, b: int) -> bool:
        return any(t.target == c.id and t.prop == "scale"
                   and min(k.frame for k in t.keyframes) < b and max(k.frame for k in t.keyframes) > a
                   for t in tracks)

    did = []
    if push and before is not None:
        n = min(int(np.clip(round(beat_f), *FLOW_PUSH_F)), before.duration_frames // 2)
        if n >= FLOW_PUSH_F[0] and not moving(before, cut - n, cut):
            tracks.append(Track(target=before.id, prop="scale", keyframes=[
                Keyframe(frame=cut - n, value=1.0, easing="hold"), Keyframe(frame=cut, value=FLOW_PUSH, easing="easeIn")]))
            did.append(f"push in over the intro's last {n} f")
    if push and after is not None:
        n = min(int(np.clip(round(0.5 * beat_f), *FLOW_SETTLE_F)), after.duration_frames // 2)
        if n >= FLOW_SETTLE_F[0] and not moving(after, cut, cut + n):
            tracks.append(Track(target=after.id, prop="scale", keyframes=[
                Keyframe(frame=cut, value=FLOW_PUSH, easing="hold"),
                Keyframe(frame=cut + n, value=1.0, easing="easeOut")]))
            did.append(f"first shot settles out of it over {n} f")
    if swell and not any(x.kind in ("riser", "reverse") and abs(x.at_frame - cut) <= 1 for x in sfx):
        sfx.append(SfxCue(kind="reverse", at_frame=cut, gain_db=FLOW_SWELL_DB,
                          duration_frames=max(round(beat_f), FLOW_SETTLE_F[1])))
        did.append("reverse swell into the cut")
    if did:
        notes.append(f"intro -> edit at frame {cut}: " + ", ".join(did) + " (the cut flows)")
    return notes


def _voice_lufs(gain_db: float) -> float:
    """Integrated loudness (stereo, LUFS) the mixer gives a talking piece: levelled to DIALOGUE_REF_LUFS mono,
    played on both channels (+3 dB), then its gain_db."""
    from .mixer import DIALOGUE_REF_LUFS

    return DIALOGUE_REF_LUFS + 10 * math.log10(2) + gain_db


def bed_level(mix, fps: int, duration_frames: int, cache_dir: Path | None = None,
              target_db: float = BED_TARGET_DB) -> list[str]:
    """Make every duck that would bury the song shallower, in place (mix.dialogue[i].duck_db), so the song under
    each talking piece sits `target_db` under the voice. Measured: the music bus exactly as the mixer builds it
    (pieces, automation, bass shelf) under the duck envelope of all the talking pieces, against each piece's
    levelled voice. A duck is only ever raised (toward 0), never deepened, and music that is silent under a
    piece (a song that enters on the drop) is left silent. Returns notes."""
    from .config import get_settings
    from .mixer import SR, _duck_envelope, frame_to_sample, integrated_lufs, mix_to_array

    talk = [d for d in mix.dialogue if d.duck_db < 0 and d.src_end > d.src_start]
    if not talk or not mix.music:
        return []
    end = min(duration_frames, max(d.at_frame + math.ceil((d.src_end - d.src_start) * fps) for d in talk) + 1)
    if end <= 0:
        return []
    cache_dir = Path(cache_dir) if cache_dir else get_settings().work_dir / "cache" / "audio"
    bus, _ = mix_to_array(mix.model_copy(update={"dialogue": [], "sfx": []}), fps=fps, duration_frames=end,
                          cache_dir=cache_dir)
    n = len(bus)

    def span(d) -> tuple[int, int]:
        a = frame_to_sample(d.at_frame, fps)
        return a, a + int(round((d.src_end - d.src_start) * SR))

    duck = _duck_envelope(n, [(*span(d), d.duck_db) for d in mix.dialogue])
    under = bus * duck[:, None]
    notes = []
    for d in talk:
        a, b = span(d)
        a, b = max(0, a), min(n, b)
        if b - a < int(0.4 * SR):
            continue
        music = integrated_lufs(under[a:b])
        if not np.isfinite(music) or music < BED_SILENT_LUFS:
            continue
        rel = music - _voice_lufs(d.gain_db)
        raise_db = target_db - rel
        if raise_db < BED_MIN_RAISE_DB:
            continue
        new = min(0.0, round(d.duck_db + raise_db, 1))
        if new - d.duck_db < BED_MIN_RAISE_DB:
            continue
        notes.append(f"song under the talking piece at frame {d.at_frame} sat {rel:+.0f} dB under the voice "
                     f"(unheard): duck {d.duck_db:+.0f} -> {new:+.0f} dB, so it sits ~{rel + new - d.duck_db:+.0f} dB "
                     "under it (bed_level)")
        d.duck_db = new
    return notes


def clean_handovers(dialogue, fps: int, beat_s: float, total_frames: int) -> list[str]:
    """Every talking piece that hands over to the song lands clean: one that ends with no other talking piece
    right after it (the intro's last line before the drop, a line mid-edit) crossfades its source room / crowd /
    bed to its isolated voice over its last CLEAN_OUT_BEATS (held to CLEAN_OUT_S); one that starts mid-edit with no
    talking piece right before it brings its room in over CLEAN_IN_S. Back-to-back pieces of one scene keep their
    room between them, a piece that ends the video keeps it to the end, voice_only pieces are already clean.
    Sets DialoguePiece.clean_out_frames / clean_in_frames (mixer._clean_edges). Returns notes."""
    spans = [(d, d.at_frame, d.at_frame + round((d.src_end - d.src_start) * fps)) for d in dialogue]
    k_out = round(float(np.clip(CLEAN_OUT_BEATS * beat_s, *CLEAN_OUT_S)) * fps)
    k_in = round(CLEAN_IN_S * fps)
    notes = []
    for d, a, b in spans:
        if d.voice_only or b - a < 4:
            continue
        follows = any(e is not d and b - 2 <= s <= b + 6 for e, s, _ in spans)
        precedes = any(e is not d and a - 6 <= t <= a + 2 for e, _, t in spans)
        if b < total_frames - 1 and not follows:
            k = min(k_out, (b - a) // 2)
            if k >= 2 and d.clean_out_frames < k:
                d.clean_out_frames = k
                notes.append(f"talking piece ending at frame {b}: its room recedes to the isolated voice over its "
                             f"last {k} f, so the words land clean and the song carries the cut (clean_handovers)")
        if a > 0 and not precedes:
            k = min(k_in, (b - a) // 2)
            if k >= 2 and d.clean_in_frames < k:
                d.clean_in_frames = k
    return notes


def settle_end(env, words, end: float, *, settle_s: float = LAND_SETTLE_S, guard_s: float = LAND_GUARD_S,
               limit: float | None = None) -> tuple[float, float]:
    """(picture_end, audio_end) for a talking span cut at `end` (source seconds) that hands over to the edit:
    the last word whose middle falls before `end` gets `settle_s` after its measured decay before the cut ("never
    cut off ending of intros some silence is fine"). The audio runs on to there unless the next word starts
    sooner (it then stops `guard_s` before that onset); the picture always runs on, up to `limit` (the source's
    next camera cut or its end). Both never come before `end`."""
    from .soundbites import _levels, refine_end, refine_start

    ws = sorted((w for w in words if str(w[0]).strip() and w[2] >= w[1]), key=lambda w: w[1])
    idx = [i for i, w in enumerate(ws) if (w[1] + w[2]) / 2 < end]
    if not idx or len(env) < 2:
        return end, end
    i = idx[-1]
    last = ws[i]
    nxt = ws[i + 1] if i + 1 < len(ws) else None
    floor, speech = _levels(env, ws[max(0, i - 6)][1], last[2])
    decay = max(last[2], refine_end(env, last[2], floor, speech, nxt[1] if nxt else None))
    want = decay + settle_s
    if limit is not None:
        want = min(want, limit)
    pic = max(end, want)
    audio = pic
    if nxt is not None:
        onset = refine_start(env, nxt[1], floor, speech, last[2])
        audio = min(audio, onset - guard_s)
    return round(pic, 3), round(max(end, audio), 3)

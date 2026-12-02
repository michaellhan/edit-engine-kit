"""Synthetic test media with known ground truth.

* Audio: a drum-machine track at a fixed BPM with a quiet intro and a louder "drop", so beat detection,
  window selection and energy-aware cutting can be tested against exact beat times.
* Video: FFmpeg lavfi sources with hard cuts at known times and a moving "subject" box, so scene detection
  and subject-aware cropping can be tested.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from .media import ffmpeg

SR = 44100


@dataclass(frozen=True)
class SynthAudioTruth:
    bpm: float
    first_beat: float
    beats: list[float]
    drop_time: float
    duration: float


def _env(n: int, decay_s: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.exp(-t / decay_s)


def _kick(rng: np.random.Generator) -> np.ndarray:
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    freq = 50 + 110 * np.exp(-t / 0.03)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    click = rng.standard_normal(n) * np.exp(-t / 0.002) * 0.3
    return (np.sin(phase) * _env(n, 0.12) + click).astype(np.float32)


def _snare(rng: np.random.Generator) -> np.ndarray:
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    noise = np.diff(noise, prepend=0.0)  # brighten
    tone = np.sin(2 * np.pi * 190 * t)
    return ((0.6 * noise + 0.5 * tone) * _env(n, 0.07)).astype(np.float32)


def _hat(rng: np.random.Generator) -> np.ndarray:
    n = int(0.06 * SR)
    noise = np.diff(np.diff(rng.standard_normal(n), prepend=0.0), prepend=0.0)
    return (noise * _env(n, 0.012) * 0.25).astype(np.float32)


def _place(track: np.ndarray, sample: np.ndarray, at_s: float, gain: float) -> None:
    i = int(round(at_s * SR))
    if i >= len(track):
        return
    j = min(len(track), i + len(sample))
    track[i:j] += gain * sample[: j - i]


def make_audio(
    path: Path,
    *,
    bpm: float = 128.0,
    bars: int = 13,
    intro_bars: int = 4,
    first_beat: float = 0.25,
    seed: int = 7,
    bpm_end: float | None = None,
) -> SynthAudioTruth:
    """Write a stereo WAV drum/bass track and return its ground truth.

    With `bpm_end`, the tempo ramps linearly (per beat) from `bpm` to `bpm_end`, like a live recording
    or a DJ transition, to exercise time-varying beat tracking.
    """
    rng = np.random.default_rng(seed)
    n_beats = bars * 4
    end_bpm = bpm if bpm_end is None else bpm_end
    intervals = [60.0 / (bpm + (end_bpm - bpm) * k / max(1, n_beats - 1)) for k in range(n_beats)]
    beats = [first_beat + float(sum(intervals[:k])) for k in range(n_beats)]
    duration = beats[-1] + intervals[-1] + 0.6
    track = np.zeros(int(duration * SR), dtype=np.float32)
    kick, snare, hat = _kick(rng), _snare(rng), _hat(rng)
    drop_beat = intro_bars * 4

    roots = [55.0, 55.0, 43.65, 49.0]  # A1, A1, F1, G1 per bar
    for k, bt in enumerate(beats):
        beat = intervals[k]
        in_drop = k >= drop_beat
        _place(track, kick, bt, 0.9 if in_drop else 0.55)
        if in_drop and k % 4 in (1, 3):
            _place(track, snare, bt, 0.55)
        subdivisions = 4 if in_drop else 2
        for s in range(subdivisions):
            _place(track, hat, bt + s * beat / subdivisions, 0.8 if in_drop else 0.5)
        if in_drop:
            # off-beat bass stab
            f = roots[(k // 4) % 4]
            n = int(beat * 0.45 * SR)
            t = np.arange(n) / SR
            saw = 2 * ((t * f * 2) % 1.0) - 1
            _place(track, (saw * _env(n, 0.12) * 0.22).astype(np.float32), bt + beat / 2, 1.0)

    # Soft pad underneath everything (sustained, so it adds texture but no onsets).
    t = np.arange(len(track)) / SR
    pad = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 261.63, 329.63)) * 0.02
    track += pad.astype(np.float32)

    track /= max(1e-6, float(np.max(np.abs(track)))) / 0.89
    stereo = np.stack([track, track], axis=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, stereo, SR, subtype="PCM_16")
    truth = SynthAudioTruth(
        bpm=bpm, first_beat=first_beat, beats=beats, drop_time=beats[drop_beat], duration=duration
    )
    path.with_suffix(".truth.json").write_text(json.dumps(asdict(truth), indent=2))
    return truth


@dataclass(frozen=True)
class SynthStructureTruth:
    bpm: float
    beats: list[float]
    downbeats: list[float]
    sections: list[dict]  # {"label", "start", "end"} in seconds; boundaries are downbeats
    drops: list[float]
    duration: float


# (label, bars). Mirrors a typical short-form edit track: intro, build, drop, breakdown, build, drop, outro.
DEFAULT_FORM: list[tuple[str, int]] = [
    ("intro", 8), ("build", 8), ("drop", 8), ("breakdown", 8), ("build", 4), ("drop", 8), ("outro", 4),
]


def _chord(freqs: list[float], n: int, gain: float) -> np.ndarray:
    t = np.arange(n) / SR
    attack = np.minimum(1.0, t / 0.02)
    tone = sum(np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) for f in freqs)
    return (tone * attack * np.exp(-t / 1.2) * gain).astype(np.float32)


def make_structured_audio(
    path: Path,
    *,
    bpm: float = 124.0,
    form: list[tuple[str, int]] | None = None,
    pickup_beats: int = 2,
    first_beat: float = 0.4,
    seed: int = 11,
) -> SynthStructureTruth:
    """A track with known bars, sections, builds and drops.

    Hard on purpose: every kick has the same level (four-on-the-floor), so the bar phase can only be
    recovered from harmonic changes, crashes and section changes, and the track opens with
    `pickup_beats` beats before bar 1, so "the first beat is the downbeat" is wrong.
    """
    rng = np.random.default_rng(seed)
    form = form or DEFAULT_FORM
    beat = 60.0 / bpm
    total_beats = pickup_beats + 4 * sum(b for _, b in form)
    beats = [first_beat + k * beat for k in range(total_beats)]
    duration = beats[-1] + beat + 1.0
    track = np.zeros(int(duration * SR), dtype=np.float32)
    kick, snare, hat = _kick(rng), _snare(rng), _hat(rng)
    crash_n = int(1.2 * SR)
    crash = (np.diff(rng.standard_normal(crash_n), prepend=0.0) * _env(crash_n, 0.4) * 0.35).astype(np.float32)
    progression = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66],
                   [164.81, 207.65, 246.94]]  # Am F G E
    bass_roots = [55.0, 43.65, 49.0, 41.2]

    for k in range(pickup_beats):  # pickup: two soft kicks + hats, no harmony
        _place(track, kick, beats[k], 0.4)
        _place(track, hat, beats[k] + beat / 2, 0.4)

    sections, drops, downbeats = [], [], []
    bar0 = 0
    for label, n_bars in form:
        sec_start = beats[pickup_beats + 4 * bar0]
        for b in range(n_bars):
            bar = bar0 + b
            db = pickup_beats + 4 * bar
            downbeats.append(beats[db])
            chord = progression[bar % 4]
            prog = b / max(1, n_bars)  # 0..1 position inside the section
            if label in ("intro", "breakdown", "outro"):
                _place(track, _chord(chord, int(4 * beat * SR), 0.05 if label != "breakdown" else 0.08), beats[db], 1)
            for q in range(4):
                bt = beats[db + q]
                if label == "intro":
                    _place(track, kick, bt, 0.45)
                    _place(track, hat, bt + beat / 2, 0.45)
                elif label == "outro":
                    _place(track, kick, bt, 0.5 * (1 - 0.6 * prog))
                    _place(track, hat, bt + beat / 2, 0.4)
                elif label == "breakdown":
                    _place(track, hat, bt + beat / 2, 0.2)
                elif label == "build":
                    if prog < 0.5:  # kick drops out for the second half of the build, as in most EDM
                        _place(track, kick, bt, 0.4)
                    rolls = 1 if prog < 0.5 else 2 if prog < 0.75 else 4  # accelerating snare roll
                    last_beat = b == n_bars - 1 and q == 3
                    if not last_beat:  # one beat of silence before the drop
                        for r in range(rolls):
                            _place(track, snare, bt + r * beat / rolls, 0.2 + 0.4 * prog)
                    _place(track, _chord(chord, int(beat * SR), 0.03 + 0.04 * prog), bt, 1)
                elif label == "drop":
                    _place(track, kick, bt, 0.9)
                    if q in (1, 3):
                        _place(track, snare, bt, 0.55)
                    for sdiv in range(4):
                        _place(track, hat, bt + sdiv * beat / 4, 0.75)
                    f = bass_roots[bar % 4]
                    n = int(beat * 0.45 * SR)
                    t = np.arange(n) / SR
                    saw = 2 * ((t * f * 2) % 1.0) - 1
                    _place(track, (saw * _env(n, 0.12) * 0.25).astype(np.float32), bt + beat / 2, 1.0)
                    if q == 0:
                        _place(track, _chord(chord, int(4 * beat * SR), 0.06), bt, 1)
            if label == "build":  # rising noise riser across the build
                n = int(4 * beat * SR)
                tt = np.arange(n) / n
                riser = np.diff(rng.standard_normal(n), prepend=0.0) * (prog + tt / n_bars) ** 2 * 0.12
                if b == n_bars - 1:
                    riser[int(0.75 * n):] = 0.0
                _place(track, riser.astype(np.float32), beats[db], 1)
        if label in ("drop", "breakdown") or bar0 == 0:
            _place(track, crash, sec_start, 1.0 if label == "drop" else 0.5)
        end = beats[pickup_beats + 4 * (bar0 + n_bars)] if pickup_beats + 4 * (bar0 + n_bars) < len(beats) \
            else beats[-1] + beat
        sections.append({"label": label, "start": sec_start, "end": end})
        if label == "drop":
            drops.append(sec_start)
        bar0 += n_bars

    track /= max(1e-6, float(np.max(np.abs(track)))) / 0.89
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, np.stack([track, track], axis=1), SR, subtype="PCM_16")
    truth = SynthStructureTruth(bpm=bpm, beats=beats, downbeats=downbeats, sections=sections, drops=drops,
                                duration=duration)
    path.with_suffix(".truth.json").write_text(json.dumps(asdict(truth), indent=2))
    return truth


# --------------------------------------------------------------------------------------------- video

W, H, FPS = 1920, 1080, 30
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-an",
       "-threads", "1", "-flags", "+bitexact", "-fflags", "+bitexact"]  # byte-identical kits: same fixtures every run


def _moving_box(color: str, size: int, x_expr: str, y_expr: str) -> str:
    return f"color=c={color}:s={size}x{size}:r={FPS}[box];[bg][box]overlay=x='{x_expr}':y='{y_expr}':shortest=1"


def make_scene_video(path: Path) -> list[float]:
    """Three visually distinct scenes, hard cuts at 4.0s and 7.0s. Returns the cut times."""
    graph = (
        f"testsrc2=s={W}x{H}:r={FPS}:d=4,format=yuv420p,setsar=1[a];"
        f"mandelbrot=s=640x360:r={FPS},trim=duration=3,scale={W}:{H},format=yuv420p,setsar=1[b];"
        f"color=c=0x1d2b3a:s={W}x{H}:r={FPS}:d=4[bg];"
        + _moving_box("white", 220, "200+t*350", "(H-h)/2+80*sin(t*3)")
        + ",format=yuv420p,setsar=1[c];"
        "[a][b][c]concat=n=3:v=1:a=0[out]"
    )
    ffmpeg(["-filter_complex", graph, "-map", "[out]", *ENC, str(path)])
    return [4.0, 7.0]


def make_dance_video(path: Path, duration: float = 8.0) -> None:
    """High-motion cellular-automaton footage with a bright subject moving across the frame."""
    graph = (
        f"life=s=480x270:r={FPS}:seed=7:ratio=0.12:mold=8:life_color=#ff3070:death_color=#200020:mold_color=#3050ff,"
        f"trim=duration={duration},scale={W}:{H}:flags=neighbor,format=yuv420p[bg];"
        + _moving_box("yellow", 260, "(W-w)/2+(W/3)*sin(t*1.7)", "(H-h)/2+120*cos(t*2.3)")
        + ",format=yuv420p,setsar=1[out]"
    )
    ffmpeg(["-filter_complex", graph, "-map", "[out]", *ENC, str(path)])


def make_cinematic_video(path: Path) -> list[float]:
    """Slow gradient 'sky' (5s) then a hard cut to animated color bars (4s). Returns cut times."""
    graph = (
        f"gradients=s={W}x{H}:r={FPS}:d=5:seed=7:speed=0.03:c0=0x0b1d3a:c1=0xd98c3a:c2=0x6a1b2a:n=3[bg];"
        + _moving_box("black", 300, "W*0.2+t*40", "H*0.55")
        + ",format=yuv420p,setsar=1[a];"
        f"smptehdbars=s={W}x{H}:r={FPS}:d=4,hue=h='t*60':s=1.2,format=yuv420p,setsar=1[b];"
        "[a][b]concat=n=2:v=1:a=0[out]"
    )
    ffmpeg(["-filter_complex", graph, "-map", "[out]", *ENC, str(path)])
    return [5.0]


def make_portrait_video(path: Path, duration: float = 6.0) -> None:
    """Native vertical (1080x1920) source, to exercise the no-crop path."""
    ffmpeg(
        [
            "-f", "lavfi",
            "-i", f"testsrc=s=1080x1920:r={FPS}:d={duration},hue=h=200:s=0.7",
            *ENC,
            str(path),
        ]
    )


def make_tracking_video(path: Path, subject_x_center: float, duration: float = 3.0) -> None:
    """Dark static background with one bright moving box jittering around `subject_x_center` (pixels)."""
    size = 200
    x0 = subject_x_center - size / 2
    graph = (
        f"color=c=0x101010:s={W}x{H}:r={FPS}:d={duration}[bg];"
        + _moving_box("white", size, f"{x0}+60*sin(t*6)", "(H-h)/2+100*cos(t*5)")
        + ",format=yuv420p,setsar=1[out]"
    )
    ffmpeg(["-filter_complex", graph, "-map", "[out]", *ENC, str(path)])


def make_all(out_dir: Path) -> dict:
    """Generate the full synthetic asset kit. Returns a manifest with ground truth."""
    vid_dir = out_dir / "footage"
    vid_dir.mkdir(parents=True, exist_ok=True)
    truth_audio = make_audio(out_dir / "music.wav")
    cuts_city = make_scene_video(vid_dir / "scenes_city.mp4")
    make_dance_video(vid_dir / "dance.mp4")
    cuts_cine = make_cinematic_video(vid_dir / "cinematic.mp4")
    make_portrait_video(vid_dir / "portrait.mp4")
    manifest = {
        "audio": str(out_dir / "music.wav"),
        "audio_truth": asdict(truth_audio),
        "footage_dir": str(vid_dir),
        "scene_cuts": {"scenes_city.mp4": cuts_city, "cinematic.mp4": cuts_cine},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


# ------------------------------------------------------------------------------- messy real-world inputs

def make_edge_case_videos(out_dir: Path) -> dict[str, Path]:
    """Clips that mimic real-world source problems: VFR, rotation metadata, HDR (PQ, 10-bit HEVC),
    anamorphic pixels, interlacing. Returns name -> path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / "base.mp4"
    ffmpeg(["-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=2", *ENC, str(base)])
    paths = {"base": base}
    paths["rotated"] = out_dir / "rotated.mp4"
    ffmpeg(["-display_rotation:v:0", "90", "-i", str(base), "-c", "copy", str(paths["rotated"])])
    paths["vfr"] = out_dir / "vfr.mp4"
    ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=60:d=4",
        "-vf", "select='if(lt(t,2),not(mod(n,2)),not(mod(n,5)))'", "-fps_mode", "vfr", *ENC, str(paths["vfr"]),
    ])
    paths["hdr"] = out_dir / "hdr.mp4"
    ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=2", "-pix_fmt", "yuv420p10le", "-c:v", "libx265",
        "-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc",
        "-tag:v", "hvc1", "-an", str(paths["hdr"]),
    ])
    paths["anamorphic"] = out_dir / "anamorphic.mp4"
    ffmpeg(["-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=2", "-vf", "setsar=4/3", *ENC, str(paths["anamorphic"])])
    paths["interlaced"] = out_dir / "interlaced.mp4"
    ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=s=720x480:r=30:d=2", "-flags", "+ildct+ilme", "-x264-params", "tff=1",
        "-field_order", "tt", *ENC, str(paths["interlaced"]),
    ])
    return paths


def _text_png(path: Path, text: str, w: int, h: int, scale: float = 2.2, box: bool = False) -> None:
    import cv2

    img = np.zeros((h, w, 4), dtype=np.uint8)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, scale, 4)
    org = ((w - tw) // 2, (h + th) // 2)
    if box:
        cv2.rectangle(img, (org[0] - 20, org[1] - th - 20), (org[0] + tw + 20, org[1] + 20), (40, 40, 200, 255), -1)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_DUPLEX, scale, (0, 0, 0, 255), 10, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_DUPLEX, scale, (255, 255, 255, 255), 4, cv2.LINE_AA)
    cv2.imwrite(str(path), img)


def make_qc_videos(out_dir: Path) -> dict[str, Path]:
    """Clips with one known defect each (plus a clean control), for footage-QC tests."""
    out_dir.mkdir(parents=True, exist_ok=True)
    p = {k: out_dir / f"{k}.mp4" for k in (
        "clean", "black", "blurry", "lowcontrast", "dup_a", "dup_b", "subtitles", "watermark", "wide", "dissolve")}
    moving = f"testsrc2=s={W}x{H}:r={FPS}:d=4"
    ffmpeg(["-f", "lavfi", "-i", moving, *ENC, str(p["clean"])])
    ffmpeg(["-f", "lavfi", "-i", f"color=c=0x050505:s={W}x{H}:r={FPS}:d=3,noise=alls=4:allf=t:all_seed=3", *ENC, str(p["black"])])
    ffmpeg(["-f", "lavfi", "-i", moving, "-vf", "gblur=sigma=14", *ENC, str(p["blurry"])])
    ffmpeg(["-f", "lavfi", "-i", moving, "-vf", "eq=contrast=0.28:brightness=0.02", *ENC, str(p["lowcontrast"])])
    zoom = f"mandelbrot=s=960x540:r={FPS},trim=duration=4,scale={W}:{H}"
    ffmpeg(["-f", "lavfi", "-i", zoom, *ENC, str(p["dup_a"])])
    ffmpeg(["-f", "lavfi", "-i", zoom, "-vf", f"eq=brightness=0.03,crop=iw*0.98:ih*0.98,scale={W}:{H}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p", "-an", str(p["dup_b"])])
    # Burned-in subtitles: a new line every second over moving footage.
    lines = ["THE FUTURE IS NOW", "DATA NEVER SLEEPS", "WHO WATCHES THEM", "AND WHAT COMES NEXT"]
    inputs, chain, last = [], [], "0:v"
    for k, line in enumerate(lines):
        png = out_dir / f"sub{k}.png"
        _text_png(png, line, W, 160)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(png)]
        chain.append(f"[{last}][{k + 1}:v]overlay=0:{H - 230}:enable='between(t,{k},{k + 0.98})'[v{k}]")
        last = f"v{k}"
    # explicit colours and points: with only a seed, ffmpeg's gradients source differs from run to run, which
    # made the subtitle QC tests flaky
    grad = (f"gradients=s={W}x{H}:r={FPS}:d=4:speed=0.03:n=4:c0=0x3050a0:c1=0xa04030:c2=0x30a060:c3=0xd0c040:"
            "x0=100:y0=100:x1=1800:y1=980:seed=7,format=yuv420p")
    ffmpeg(["-f", "lavfi", "-i", grad,
            *inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]", "-t", "4", *ENC, str(p["subtitles"])])
    logo = out_dir / "logo.png"
    _text_png(logo, "NEWS24", 360, 120, scale=1.6, box=True)
    ffmpeg(["-f", "lavfi", "-i", zoom, "-loop", "1", "-framerate", str(FPS), "-i", str(logo), "-filter_complex",
            f"[0:v][1:v]overlay={W - 420}:50:shortest=1", "-t", "4", *ENC, str(p["watermark"])])
    wide = (f"color=c=0x101820:s={W}x{H}:r={FPS}:d=4[bg];color=c=orange:s=200x420:r={FPS}[a];"
            f"color=c=cyan:s=200x420:r={FPS}[b];"
            "[bg][a]overlay=x='120+90*sin(t*5)':y='(H-h)/2+60*cos(t*4)':shortest=1[t];"
            "[t][b]overlay=x='W-320+90*cos(t*6)':y='(H-h)/2+60*sin(t*3)':shortest=1,format=yuv420p")
    ffmpeg(["-filter_complex", wide, *ENC, str(p["wide"])])
    # Two different shots joined by a 0.6 s cross-dissolve (shot detectors look for abrupt change).
    ffmpeg(["-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}:d=3", "-f", "lavfi", "-i", zoom.replace("duration=4", "duration=3"),
            "-filter_complex", "[0:v]format=yuv420p,setsar=1[a];[1:v]format=yuv420p,setsar=1[b];"
            "[a][b]xfade=transition=dissolve:duration=0.6:offset=2.2,format=yuv420p", *ENC, str(p["dissolve"])])
    return p


def make_stage_lighting_video(path: Path, duration: float = 6.0) -> None:
    """One static shot whose colour and brightness jump every 0.4-0.5 s (concert/stage lighting) plus two
    white strobe frames: zero real cuts."""
    still = path.with_suffix(".png")
    ffmpeg(["-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=1", "-frames:v", "1", str(still)])
    ffmpeg([
        "-loop", "1", "-i", str(still), "-vf",
        "hue=h='120*mod(floor(t*2.5),3)':b='if(mod(floor(t*2),2),2.5,-2)':s='1+0.8*mod(floor(t*3),2)',"
        "drawbox=enable='between(n,60,61)+between(n,120,121)':c=white@0.85:t=fill,format=yuv420p",
        "-t", str(duration), "-r", str(FPS), *ENC, str(path),
    ])
    still.unlink(missing_ok=True)


def make_whip_pan_video(path: Path, duration: float = 5.0) -> None:
    """Handheld-style fast back-and-forth pan over one large image: lots of motion, zero cuts."""
    still = path.with_suffix(".png")
    ffmpeg(["-f", "lavfi", "-i", "mandelbrot=s=3840x1080:r=30,trim=duration=0.04", "-frames:v", "1", str(still)])
    ffmpeg([
        "-loop", "1", "-i", str(still), "-vf", "crop=1920:1080:'1920*(0.5+0.5*sin(t*4))':0,format=yuv420p",
        "-t", str(duration), "-r", str(FPS), *ENC, str(path),
    ])
    still.unlink(missing_ok=True)


# -- reference edits ------------------------------------------------------------------------------------

REF_W, REF_H = 540, 960
_REF_SOURCES = [
    "testsrc2=s={w}x{h}:r={fps}:d={d}",
    "mandelbrot=s=320x568:r={fps},trim=duration={d},scale={w}:{h}",
    # explicit colours/points: a seed alone does not make ffmpeg's gradients source reproducible
    "gradients=s={w}x{h}:r={fps}:d={d}:speed=0.05:n=3:c0=0x204090:c1=0xb05030:c2=0x40b070:"
    "x0=40:y0=60:x1=500:y1=900:seed={k}",
    "life=s=270x480:r={fps}:ratio=0.2:mold=6:seed={k},trim=duration={d},scale={w}:{h}:flags=neighbor",
    "smptehdbars=s={w}x{h}:r={fps}:d={d},hue=h='t*40'",
    "cellauto=s=270x480:r={fps}:rule=110:seed={k},trim=duration={d},scale={w}:{h}:flags=neighbor",
    "rgbtestsrc=s={w}x{h}:r={fps}:d={d},rotate=a='t*0.6'",
    "color=c=0x223344:s={w}x{h}:r={fps}:d={d},drawgrid=w=60:h=60:t=3:c=white@0.8",
]


@dataclass(frozen=True)
class SynthReferenceTruth:
    bpm: float
    beats_per_cut: int
    cuts: list[float]
    flashes: list[float]
    letterbox: float
    graded: bool
    duration: float
    slowmo_shot: tuple[float, float] | None = None
    shake_shot: tuple[float, float] | None = None


def make_reference_edit(
    path: Path,
    music: Path,
    *,
    beats_per_cut: int = 2,
    flash_every: int = 4,
    graded: bool = True,
    letterbox: float = 0.1,
    bpm: float = 120.0,
    bars: int = 8,
    seed: int = 5,
    slowmo_shot: int | None = 3,
    shake_shot: int | None = 7,
) -> SynthReferenceTruth:
    """A finished vertical 'edit' with known style: a hard cut every `beats_per_cut` beats of its own music
    (frame-aligned: 120 BPM = 15 frames/beat, first beat at frame 15), a 2-frame white flash on every
    `flash_every`-th cut, optionally a grade (desaturated, warm, more contrast) with letterbox bars, one 2x
    frame-repeat slow-motion shot and one handheld-shake shot (shot indices; None to leave out)."""
    truth_audio = make_audio(music, bpm=bpm, bars=bars, intro_bars=2, first_beat=0.5, seed=seed)
    fpb = round(FPS * 60.0 / bpm)
    total = int(truth_audio.duration * FPS)
    cut_frames = list(range(15 + fpb * beats_per_cut, total - fpb, fpb * beats_per_cut))
    bounds = [0, *cut_frames, total]
    parts, labels = [], []
    for k, (a, b) in enumerate(zip(bounds[:-1], bounds[1:], strict=True)):
        d = (b - a) / FPS
        if k == slowmo_shot:  # half-speed cellular automaton: every frame shown twice
            src = (f"life=s=270x480:r={FPS}:ratio=0.2:mold=6:seed={k},trim=duration={d / 2 + 0.1},"
                   f"scale={REF_W}:{REF_H}:flags=neighbor,setpts=2*PTS,fps={FPS}")
        elif k == shake_shot:  # textured still with a decaying impact shake (crop jitters back and forth)
            src = (f"color=c=0x203040:s={REF_W + 80}x{REF_H + 80}:r={FPS}:d={d},drawgrid=w=48:h=48:t=4:c=white@0.9,"
                   f"crop=w={REF_W}:h={REF_H}:x='40+30*sin(n*2.3)*exp(-n/8)':y='40+24*cos(n*1.9)*exp(-n/8)'")
        else:
            src = _REF_SOURCES[k % len(_REF_SOURCES)].format(w=REF_W, h=REF_H, fps=FPS, d=d, k=seed + k)
        parts.append(f"{src},trim=end_frame={b - a},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[s{k}]")
        labels.append(f"[s{k}]")
    flash_frames = cut_frames[flash_every - 1 :: flash_every] if flash_every else []
    post = []
    if graded:
        post.append("eq=saturation=0.45:contrast=1.25,colorbalance=rm=0.15:gm=0.03:bm=-0.15")
    if flash_frames:
        cond = "+".join(f"between(n,{f},{f + 1})" for f in flash_frames)
        post.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='{cond}'")
    if graded and letterbox:
        bar = int(REF_H * letterbox)
        post.append(f"drawbox=x=0:y=0:w=iw:h={bar}:color=black:t=fill,"
                    f"drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:color=black:t=fill")
    graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=1:a=0"
    graph += ("," + ",".join(post) if post else "") + ",format=yuv420p[out]"
    ffmpeg(["-filter_complex", graph, "-i", str(music), "-map", "[out]", "-map", "0:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "128k", "-shortest", str(path)])
    return SynthReferenceTruth(
        bpm=bpm, beats_per_cut=beats_per_cut, cuts=[f / FPS for f in cut_frames],
        flashes=[f / FPS for f in flash_frames], letterbox=letterbox if graded else 0.0, graded=graded,
        duration=total / FPS,
        slowmo_shot=(bounds[slowmo_shot] / FPS, bounds[slowmo_shot + 1] / FPS) if slowmo_shot is not None else None,
        shake_shot=(bounds[shake_shot] / FPS, bounds[shake_shot + 1] / FPS) if shake_shot is not None else None,
    )


# ---- per-frame renderer / tracking fixtures (numpy-drawn, exact ground truth) ----


def _encode_frames(path: Path, frames, w: int, h: int, fps: int) -> None:
    """Encode an iterable of BGR uint8 frames to H.264 (every frame a keyframe-close GOP for exact seeks)."""
    import subprocess

    from .media import require_binary

    proc = subprocess.Popen(
        [require_binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
         "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset",
         "veryfast", "-crf", "14", "-g", "10", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-vf",
         "scale=out_color_matrix=bt709:out_range=tv", str(path)],
        stdin=subprocess.PIPE,
    )
    for f in frames:
        proc.stdin.write(np.ascontiguousarray(f).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"encoding {path} failed")


INDEX_BITS = 10


def make_frame_index_video(path: Path, *, w: int = 640, h: int = 360, fps: int = FPS, frames: int = 150) -> int:
    """Each frame shows its own index as INDEX_BITS stacked black/white rows in a centre column (x 45-55%),
    readable after any centred 9:16 crop and resize. Returns the frame count. Decode with read_frame_index."""

    def gen():
        rows = h // INDEX_BITS
        for i in range(frames):
            f = np.full((h, w, 3), 90, np.uint8)
            for b in range(INDEX_BITS):
                if (i >> b) & 1:
                    f[b * rows:(b + 1) * rows, int(w * 0.45):int(w * 0.55)] = 255
                else:
                    f[b * rows:(b + 1) * rows, int(w * 0.45):int(w * 0.55)] = 0
            yield f

    _encode_frames(path, gen(), w, h, fps)
    return frames


def read_frame_index(frame: np.ndarray, x0: float = 0.45, x1: float = 0.55,
                     y0: float = 0.0, y1: float = 1.0) -> int:
    """Index encoded by make_frame_index_video in the region [x0,x1]x[y0,y1] of `frame` (fractions)."""
    h, w = frame.shape[:2]
    col = frame[int(h * y0):int(h * y1), int(w * (x0 + 0.3 * (x1 - x0))):int(w * (x1 - 0.3 * (x1 - x0)))]
    g = col.mean(axis=(1, 2))
    n = len(g)
    val = 0
    for b in range(INDEX_BITS):
        seg = g[int(n * (b + 0.3) / INDEX_BITS):int(n * (b + 0.7) / INDEX_BITS)]
        if seg.mean() > 128:
            val |= 1 << b
    return val


@dataclass(frozen=True)
class MovingSquareTruth:
    w: int
    h: int
    fps: int
    frames: int
    size: int
    x0: float  # square centre x at t=0 (px)
    vx: float  # px per second
    y: float  # centre y (px)
    jitter: float  # +- px of a fast sinusoidal wobble in x (0 = straight line)

    def center(self, t: float) -> tuple[float, float]:
        return self.x0 + self.vx * t + self.jitter * np.sin(2 * np.pi * 1.5 * t), self.y


def make_moving_square_video(path: Path, *, w: int = 640, h: int = 360, fps: int = FPS, frames: int = 120,
                             size: int = 48, x0: float = 80.0, vx: float = 120.0, y: float | None = None,
                             jitter: float = 0.0, textured: bool = True, seed: int = 3) -> MovingSquareTruth:
    """A textured square moving at constant velocity (+ optional wobble) over a static noise background.
    Anti-aliased sub-pixel placement, so positions between frames are well defined."""
    import cv2

    rng = np.random.default_rng(seed)
    bg = cv2.GaussianBlur((rng.random((h, w)) * 60 + 30).astype(np.float32), (0, 0), 1.2)
    bg = np.repeat(bg[..., None], 3, axis=2)
    tex = np.full((size, size, 3), (40, 200, 255), np.float32)
    if textured:
        tex[::8, :] = (255, 255, 255)
        tex[:, ::8] = (0, 0, 120)
    truth = MovingSquareTruth(w, h, fps, frames, size, x0, vx, h / 2 if y is None else y, jitter)

    def gen():
        for i in range(frames):
            cx, cy = truth.center(i / fps)
            M = np.float32([[1, 0, cx - size / 2], [0, 1, cy - size / 2]])
            sq = cv2.warpAffine(tex, M, (w, h), flags=cv2.INTER_LINEAR)
            a = cv2.warpAffine(np.ones((size, size), np.float32), M, (w, h), flags=cv2.INTER_LINEAR)[..., None]
            yield np.clip(bg * (1 - a) + sq * a, 0, 255).astype(np.uint8)

    _encode_frames(path, gen(), w, h, fps)
    return truth


def make_burst_video(path: Path, *, burst_at: float = 1.4, burst_s: float = 0.2, duration: float = 3.0,
                     w: int = 640, h: int = 360, fps: int = FPS, seed: int = 5) -> float:
    """A calm shot with one burst of action: a small square drifts slowly over a static noise background, and
    at `burst_at` a large bright block sweeps across the frame for `burst_s`. Returns the true motion apex
    (the burst's middle), the instant an editor would put on the beat."""
    import cv2

    rng = np.random.default_rng(seed)
    bg = cv2.GaussianBlur((rng.random((h, w)) * 60 + 30).astype(np.uint8), (0, 0), 1.2)
    bg = np.repeat(bg[..., None], 3, axis=2)

    def gen():
        for i in range(round(duration * fps)):
            t = i / fps
            f = bg.copy()
            x = int(100 + 20 * t)  # slow drift: a little motion everywhere
            f[160:200, x:x + 40] = (60, 180, 240)
            u = (t - burst_at) / burst_s
            if 0 <= u <= 1:
                bx = int(-200 + u * (w + 200))
                f[60:300, max(0, bx):max(0, bx + 200)] = (255, 255, 255)
            yield f

    _encode_frames(path, gen(), w, h, fps)
    return burst_at + burst_s / 2


def make_occluder_video(path: Path, *, enter_at: float = 2.0, slide_s: float = 0.5, cover_s: float = 1.5,
                        duration: float = 5.0, w: int = 640, h: int = 360, fps: int = FPS,
                        seed: int = 7) -> tuple[float, float]:
    """A sharp, busy scene (fine noise with a drifting square) that a passer-by covers: at `enter_at` a
    large, soft, orange shape slides in from the right over `slide_s`, fills the centre 9:16 window for
    `cover_s`, then slides out the way it came. Returns (enter_at, the moment the window is fully covered)."""
    import cv2

    rng = np.random.default_rng(seed)
    bg = cv2.GaussianBlur((rng.random((h, w * 2, 3)) * 200 + 25).astype(np.uint8), (0, 0), 0.8)
    ramp = np.linspace(0.85, 1.0, h, dtype=np.float32)[:, None, None]
    cloth = (np.array([40, 110, 210], np.float32)[None, None, :] * ramp).astype(np.uint8)  # orange (BGR)
    x_full = 150

    def gen():
        for i in range(round(duration * fps)):
            t = i / fps
            x = int(10 * t)  # a slow handheld drift
            f = bg[:, x:x + w].copy()
            f[150:210, 260 + x:320 + x] = (255, 255, 255)
            if t < enter_at:
                left = w
            elif t < enter_at + slide_s:
                left = int(w - (w - x_full) * (t - enter_at) / slide_s)
            elif t < enter_at + slide_s + cover_s:
                left = x_full
            else:
                left = min(w, int(x_full + (w - x_full) * (t - enter_at - slide_s - cover_s) / slide_s))
            if left < w:
                f[:, left:] = np.broadcast_to(cloth, (h, w - left, 3))
            yield f

    _encode_frames(path, gen(), w, h, fps)
    return enter_at, enter_at + slide_s * (w - 421) / (w - x_full)  # the 9:16 window's right edge is x 421

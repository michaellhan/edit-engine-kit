"""Animatic (ffmpeg-only rough cut): exact length, cuts on the right frames, in-points, slow motion, gaps,
fitted layouts, a crop that follows a moving track, flashes and beat ticks, frame ranges, the segment cache
and the audio. All media are synthetic (solid colours, frame-index and moving-square clips from synth.py)."""

import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

from edit_engine.animatic import _enable, owners, parse_frames, render_animatic
from edit_engine.edl import Clip, ClipSource, EditPlan, Impact, TextOverlay, Word
from edit_engine.synth import make_frame_index_video, make_moving_square_video, read_frame_index

FPS = 30
W, H = 270, 480
DURATION = 215


def _ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("animatic")
    for name, colour in (("red", "red"), ("blue", "blue")):
        _ff("-f", "lavfi", "-i", f"color=c={colour}:s=640x360:r=30:d=4", "-c:v", "libx264", "-preset", "ultrafast",
            "-g", "10", "-pix_fmt", "yuv420p", str(d / f"{name}.mp4"))
    make_frame_index_video(d / "index.mp4", frames=150)
    truth = make_moving_square_video(d / "square.mp4", frames=120, vx=120.0)
    _ff("-f", "lavfi", "-i", "sine=frequency=220:duration=12:sample_rate=48000", "-ac", "2", str(d / "music.wav"))
    _ff("-f", "lavfi", "-i", "sine=frequency=660:duration=6:sample_rate=48000", "-ac", "2", str(d / "voice.wav"))
    return {"dir": d, "square_truth": truth}


def _clip(cid: str, path: Path, frm: int, dur: int, start: float, **kw) -> Clip:
    speed = kw.pop("speed", 1.0)
    return Clip(id=cid, src=f"clips/{cid}.mp4", from_frame=frm, duration_frames=dur, speed=speed,
                source=ClipSource(path=str(path), start=start, duration=dur * speed / FPS, segment_id=cid, **kw))


def _plan(media, *, mix: bool) -> EditPlan:
    d = media["dir"]
    fx = json.loads((Path(__file__).parent / "fixtures" / "edit_plan.sample.json").read_text())
    plan = EditPlan.model_validate(fx)
    tr = media["square_truth"]
    track = [[t, tr.center(t)[0] / tr.w, tr.center(t)[1] / tr.h, 1.0] for t in np.arange(0.0, 4.0, 0.2)]
    plan.duration_frames = DURATION
    plan.look.grade.contrast, plan.look.grade.saturate, plan.look.grade.brightness = 1.0, 1.0, 1.0
    plan.look.grade.letterbox = 0.0
    plan.look.flash_mode = "color"
    plan.clips = [
        _clip("c0", d / "red.mp4", 0, 37, 0.5),
        _clip("c1", d / "blue.mp4", 37, 23, 0.5),
        # 60-70: gap (black)
        _clip("c2", d / "index.mp4", 70, 20, 1.0),  # frame 70 shows source frame 30
        _clip("c3", d / "red.mp4", 90, 15, 1.0, layout="fitBlack"),
        _clip("c4", d / "index.mp4", 105, 20, 2.0, speed=0.5),  # source frame 60, half speed
        _clip("c5", d / "square.mp4", 125, 90, 0.5, track=track),  # crop follows the moving square
    ]
    plan.impacts = [Impact(frame=45, kind="flash", intensity=1.0, duration_frames=4)]
    plan.beat_frames = [10, 100]
    plan.texts = [TextOverlay(text="hello there", from_frame=130, duration_frames=20, preset="caption",
                              words=[Word(text="hello", frame=130), Word(text="there", frame=140, emph=True)])]
    plan.tracks, plan.fx = [], []
    plan.audio.source_path = str(d / "music.wav")
    plan.audio.start, plan.audio.end = 1.0, 1.0 + DURATION / FPS
    if mix:
        from edit_engine.edl import AudioMix, DialoguePiece, MusicPiece

        plan.audio.mix = AudioMix(
            music=[MusicPiece(path=str(d / "music.wav"), src_start=1.0, src_end=1.0 + DURATION / FPS, at_frame=0,
                              fade_out_frames=8)],
            dialogue=[DialoguePiece(path=str(d / "voice.wav"), src_start=0.5, src_end=2.5, at_frame=30,
                                    voice_only=True)],
            target_lufs=-14.0)
    else:
        plan.audio.mix = None
    return plan


def _write_job(media, name: str, *, mix: bool) -> Path:
    job = media["dir"] / name
    job.mkdir(exist_ok=True)
    (job / "plan.json").write_text(_plan(media, mix=mix).model_dump_json(by_alias=True))
    return job


def _decode(path: Path, pix: str = "rgb24") -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", pix, "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def _probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                          "stream=codec_type,nb_read_frames,duration,width,height", "-of", "json", str(path)],
                         capture_output=True, check=True, text=True).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


def _centre(f: np.ndarray) -> np.ndarray:
    return f[int(H * 0.3):int(H * 0.6), int(W * 0.3):int(W * 0.7)].reshape(-1, 3).mean(axis=0)


def _square_x(frame_bgr: np.ndarray) -> float:
    f = frame_bgr.astype(np.int16)
    m = ((f[..., 2] > 150) & (f[..., 1] > 120) & (f[..., 0] < 140)).astype(np.float64)
    m += (f[..., 2] > 200) & (f[..., 1] > 200) & (f[..., 0] > 200)
    m[int(H * 0.9):] = 0  # beat bar / text band free zone
    ys, xs = np.nonzero(m)
    return float(xs.mean()) if len(xs) else math.nan


@pytest.fixture(scope="module")
def rendered(media):
    job = _write_job(media, "job_plain", mix=False)
    cache = media["dir"] / "cache"
    r = render_animatic(job, cache_dir=cache, audio_cache_dir=media["dir"] / "audio_cache")
    return {"job": job, "result": r, "cache": cache, "frames": _decode(r.path), "bgr": _decode(r.path, "bgr24")}


def test_length_is_exact(rendered):
    r = rendered["result"]
    assert r.path == rendered["job"] / "animatic.mp4"
    info = _probe(r.path)
    v, a = info["video"], info["audio"]
    assert (int(v["width"]), int(v["height"])) == (W, H)
    assert int(v["nb_read_frames"]) == DURATION
    assert abs(float(v["duration"]) - DURATION / FPS) <= 1 / FPS
    assert abs(float(a["duration"]) - DURATION / FPS) <= 1 / FPS
    assert len(rendered["frames"]) == DURATION


def test_cuts_land_on_their_frames(rendered):
    fr = rendered["frames"]
    red, blue = _centre(fr[36]), _centre(fr[37])
    assert red[0] > 150 and red[2] < 80, red  # last frame of the red clip
    assert blue[2] > 150 and blue[0] < 80, blue  # first frame of the blue clip
    assert _centre(fr[59])[2] > 150  # last blue frame
    assert _centre(fr[60]).max() < 20 and _centre(fr[69]).max() < 20  # the gap is black
    assert _centre(fr[70]).mean() > 20  # the index clip starts exactly at 70


def test_in_points_and_slow_motion(rendered):
    fr = rendered["frames"]
    assert read_frame_index(fr[70]) == 30  # source.start 1.0 s = source frame 30
    assert read_frame_index(fr[89]) == 49
    assert read_frame_index(fr[105]) == 60  # half speed from 2.0 s
    assert abs(read_frame_index(fr[124]) - 69.5) <= 1.0  # 19 frames at 0.5x = 9.5 source frames later


def test_fit_black_layout(rendered):
    f = rendered["frames"][95]
    assert _centre(f)[0] > 150  # the fitted red frame
    assert f[: int(H * 0.15)].max() < 30  # black above it (a 16:9 frame fitted to the width)


def test_crop_follows_the_track(rendered):
    bgr = rendered["bgr"]
    xs = [_square_x(bgr[k]) for k in (126, 170, 212)]  # the square moves ~360 source px across the clip
    assert all(abs(x - W / 2) < W * 0.2 for x in xs), xs


def test_flash_and_beat_ticks(rendered):
    fr = rendered["frames"]
    assert fr[45].mean() > fr[50].mean() + 60  # white flash on its frame, gone after its 4 frames
    bottom = lambda f: f[-3:].reshape(-1, 3).mean(axis=0)  # noqa: E731
    assert bottom(fr[10]).min() > 180 and bottom(fr[11]).min() > 180  # beat tick: 2 white frames
    assert bottom(fr[12])[2] < 100  # red clip again under the bar


def test_listing(rendered):
    txt = rendered["result"].txt.read_text()
    assert rendered["result"].txt == rendered["job"] / "animatic.txt"
    assert "index.mp4 @ 1.000" in txt and "fitBlack" in txt
    assert "'hello there'" in txt and "there*@140" in txt
    assert "black: 60-70" in txt
    assert "NOT IN THE ANIMATIC" in txt


def test_rerun_uses_the_cache(rendered, media):
    r = render_animatic(rendered["job"], cache_dir=rendered["cache"], audio_cache_dir=media["dir"] / "audio_cache")
    assert r.stats["cut"] == 0 and r.stats["cached"] == r.stats["segments"]
    assert r.stats["audio_cached"]


def test_frame_range(rendered, media):
    r = render_animatic(rendered["job"], frames="30-50", cache_dir=rendered["cache"],
                        audio_cache_dir=media["dir"] / "audio_cache")
    assert r.path.name == "animatic-f30-50.mp4" and r.frames == (30, 50)
    fr = _decode(r.path)
    assert len(fr) == 20
    assert _centre(fr[6])[0] > 150 and _centre(fr[7])[2] > 150  # the cut at timeline frame 37
    assert int(_probe(r.path)["video"]["nb_read_frames"]) == 20


def test_mixed_audio(media):
    job = _write_job(media, "job_mix", mix=True)
    r = render_animatic(job, cache_dir=media["dir"] / "cache", audio_cache_dir=media["dir"] / "audio_cache")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(r.path), "-f", "f32le", "-ac", "1", "-ar", "8000", "-"],
                         capture_output=True, check=True).stdout
    y = np.frombuffer(raw, np.float32)
    assert abs(len(y) / 8000 - DURATION / FPS) < 0.1
    assert np.sqrt(np.mean(y**2)) > 0.01  # music is there
    txt = r.txt.read_text()
    assert "voice_only" in txt and "no cached isolated voice" in txt  # demucs never runs for an animatic


def test_later_clip_is_on_top(media):
    plan = _plan(media, mix=False)
    plan.clips[1] = _clip("c1", media["dir"] / "blue.mp4", 30, 30, 0.5)  # overlaps the red clip's tail
    own = owners(plan)
    assert own[29] == 0 and own[30] == 1 and own[59] == 1 and own[60] == -1


def test_parse_frames_and_enable():
    assert parse_frames("300-420", 1000) == (300, 420)
    assert parse_frames("900-", 1000) == (900, 1000)
    assert parse_frames("0-5000", 1000) == (0, 1000)
    with pytest.raises(ValueError):
        parse_frames("50-50", 1000)
    assert _enable([5, 1, 2, 3, 9]) == "between(n,1,3)+eq(n,5)+eq(n,9)"

"""Videos reach Gemini with an explicit sampling rate (its 1 fps default cannot see an edit's cuts)."""

from edit_engine.ai.gemini import MAX_VIDEO_FRAMES, VIDEO_FPS, Image, _part, video_fps, video_image
from edit_engine.synth import make_portrait_video


def test_video_fps_caps_long_videos():
    assert video_fps(16.0) == VIDEO_FPS
    assert video_fps(0.0) == VIDEO_FPS
    assert video_fps(120.0) == round(MAX_VIDEO_FRAMES / 120.0, 2)
    assert video_fps(10_000.0) == 1.0


def test_video_part_carries_fps_and_cache_key_changes():
    v = Image(data=b"x", mime="video/mp4", label="A:", fps=8.0)
    part = _part(v)
    assert part.video_metadata is not None and part.video_metadata.fps == 8.0
    assert part.inline_data.mime_type == "video/mp4"
    assert Image(data=b"x", mime="video/mp4", label="A:").digest != v.digest  # old 1 fps answers aren't reused
    img = _part(Image(data=b"\xff\xd8", label="still"))
    assert img.video_metadata is None  # stills are unchanged


def test_video_image_probes_duration(tmp_path):
    p = tmp_path / "v.mp4"
    make_portrait_video(p, duration=2.0)
    im = video_image(p, "clip:")
    assert im.fps == VIDEO_FPS and im.mime == "video/mp4" and im.label == "clip:"

"""Real-world input problems, reproduced synthetically (mechanics only, not real-footage validation)."""

from pathlib import Path

import pytest

from edit_engine.ingest import ingest, probe_source
from edit_engine.media import ffprobe_json, probe_video
from edit_engine.scenes import detect_shots
from edit_engine.synth import make_edge_case_videos, make_stage_lighting_video, make_whip_pan_video


@pytest.fixture(scope="module")
def edge(tmp_path_factory):
    return make_edge_case_videos(tmp_path_factory.mktemp("edge"))


def _vstream(path):
    return next(s for s in ffprobe_json(path)["streams"] if s["codec_type"] == "video")


def test_clean_source_uses_fast_path(edge, tmp_path):
    src = ingest(edge["base"], tmp_path)
    assert not src.normalized and src.path == str(edge["base"])


@pytest.mark.parametrize(
    "name,issue",
    [("rotated", "rotation90"), ("vfr", "vfr"), ("hdr", "hdr"), ("anamorphic", "non_square_pixels"),
     ("interlaced", "interlaced")],
)
def test_problems_detected(edge, name, issue):
    assert issue in probe_source(edge[name]).issues


def test_rotation_is_baked_in(edge, tmp_path):
    src = ingest(edge["rotated"], tmp_path)
    v = _vstream(src.path)
    assert (v["width"], v["height"]) == (720, 1280)
    assert not any("rotation" in sd for sd in v.get("side_data_list", []) or [])


def test_vfr_becomes_cfr(edge, tmp_path):
    out = Path(ingest(edge["vfr"], tmp_path).path)
    assert not probe_source(out).vfr
    assert probe_video(out).fps in (30.0, 60.0)


def test_hdr_becomes_bt709_8bit(edge, tmp_path):
    v = _vstream(ingest(edge["hdr"], tmp_path).path)
    assert v["pix_fmt"] == "yuv420p"
    assert v.get("color_transfer") == "bt709" and v.get("color_primaries") == "bt709"


def test_anamorphic_becomes_square(edge, tmp_path):
    v = _vstream(ingest(edge["anamorphic"], tmp_path).path)
    assert v.get("sample_aspect_ratio", "1:1") in ("1:1", "0:1")
    assert abs(v["width"] / v["height"] - (1280 * 4 / 3) / 720) < 0.01


def test_ingest_is_cached(edge, tmp_path):
    a = ingest(edge["rotated"], tmp_path)
    b = ingest(edge["rotated"], tmp_path)
    assert a.path == b.path and b.normalized


def test_whip_pan_is_not_a_cut(tmp_path):
    p = tmp_path / "whip.mp4"
    make_whip_pan_video(p)
    assert len(detect_shots(p)) == 1


def test_stage_lighting_and_strobes_are_not_cuts(tmp_path):
    p = tmp_path / "stage.mp4"
    make_stage_lighting_video(p)
    assert len(detect_shots(p)) == 1


def test_real_cuts_survive_verification(kit):
    from edit_engine.scenes import detect_shots as ds

    shots = ds(Path(kit["footage_dir"]) / "scenes_city.mp4")
    assert [round(s.start, 1) for s in shots] == [0.0, 4.0, 7.0]

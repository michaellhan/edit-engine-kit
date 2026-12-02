"""Words behind the subject (behind.py): which giant words go behind, the masks, staging (offline, synthetic mattes)."""

from pathlib import Path

import cv2
import numpy as np

from edit_engine.behind import (
    BehindRules,
    apply_behind,
    cover_in,
    giant_groups,
    rules_of,
    stage_masks,
    word_box,
)
from edit_engine.edl import EditPlan, TextOverlay, Word

FIXTURE = Path(__file__).parent / "fixtures" / "edit_plan.sample.json"
MW, MH = 54, 96  # synthetic matte size (9:16)


def plan_with(tmp_path: Path, texts: list[TextOverlay]) -> EditPlan:
    plan = EditPlan.model_validate_json(FIXTURE.read_text())
    src = tmp_path / "source.mp4"
    src.write_bytes(b"x")  # render_key stats the source
    for c in plan.clips:
        c.source.path = str(src)
    return plan.model_copy(update={"texts": texts})


def giant(text: str, a: int, n: int, blend: str = "difference") -> TextOverlay:
    return TextOverlay(text=text, from_frame=a, duration_frames=n, preset="franz", words=[Word(text=text, frame=a)],
                       font_family="League Gothic", color="#ffffff", fill=0.5, width=0.94, blend=blend)


def disc_matte(share_of_box: float):
    """A matte_fn whose subject is a centred block covering about `share_of_box` of a long giant word's box."""
    def fn(proxy, n, fps, rules, cache):
        m = np.zeros((n, MH, MW), np.uint8)
        if share_of_box > 0:
            # the word box is ~0.94 W x 0.5 H around the centre: cover that share of its height, full box width
            h = int(round(share_of_box * 0.5 * MH))
            m[:, MH - (MH // 4) - h:MH - MH // 4, 2:MW - 2] = 255  # rising from the box's bottom edge
        return m, "person"
    return fn


def no_proxy(clip, plan, out, scale, cache):
    return out  # never read: the colour falls back to white


RULES = BehindRules(enabled=True)


def test_franz_enables_behind_and_rules_load():
    r = rules_of("franz")
    assert r.enabled and 0 < r.min_cover < r.max_cover < r.peak_cover <= 1
    assert not rules_of({}).enabled


def test_word_box_follows_the_renderer():
    long = word_box(giant("INDESTRUCTIBLE", 0, 10), 1080, 1920)
    short = word_box(giant("RED", 0, 10), 1080, 1920)
    assert abs((long[2] - long[0]) - 0.94) < 1e-6  # fitted to the card width
    assert (short[2] - short[0]) < 0.7  # capped at 0.32 H font size
    assert abs((long[0] + long[2]) / 2 - 0.5) < 1e-6 and abs(long[3] - long[1] - 0.5) < 1e-6


def test_strobe_pieces_are_one_word():
    ts = [giant("RIOT", 100, 15), giant("RIOT", 122, 7), giant("RIOT", 136, 7), giant("RED", 300, 10)]
    assert giant_groups(ts) == [[0, 1, 2], [3]]


def test_cover_in():
    m = np.zeros((100, 100), np.uint8)
    m[50:, :] = 255
    assert abs(cover_in(m, [0, 0, 1, 1]) - 0.5) < 1e-6
    assert cover_in(m, [0, 0, 1, 0.5]) == 0.0


def test_partly_covered_word_goes_behind_with_masks(tmp_path):
    texts = [giant("INDESTRUCTIBLE", 60, 15), giant("INDESTRUCTIBLE", 82, 6)]  # both pieces in c001 (56-112)
    plan = plan_with(tmp_path, texts)
    new, notes = apply_behind(plan, style="franz", cache_dir=tmp_path, matte_fn=disc_matte(0.3), proxy_fn=no_proxy,
                              out_root=tmp_path / "behind")
    a, b = new.texts
    assert a.matte and a.matte == b.matte and a.matte.startswith("mattes/b")
    assert a.behind == b.behind == "c001"
    assert a.blend == "" and b.blend == ""  # behind the subject, not a difference blend
    assert any("behind the subject in c001" in n for n in notes)
    folder = tmp_path / "behind" / Path(a.matte).name
    files = sorted(p.name for p in folder.glob("f*.png"))
    assert files == [f"f{f:05d}.png" for f in [*range(60, 75), *range(82, 88)]]
    png = cv2.imread(str(folder / "f00060.png"), cv2.IMREAD_UNCHANGED)
    assert png.shape[2] == 4 and (png[..., :3] == 255).all()
    h = png.shape[0]
    assert png[int(h * 0.7), png.shape[1] // 2, 3] == 0  # on the subject: the word is hidden
    assert png[int(h * 0.3), png.shape[1] // 2, 3] == 255  # above it: the word shows


def test_word_mostly_hidden_or_not_touched_stays_in_front(tmp_path):
    for share, why in [(0.9, "would be lost"), (0.0, "nothing to go behind")]:
        plan = plan_with(tmp_path, [giant("UNBREAKABLE", 60, 12)])
        new, notes = apply_behind(plan, style="franz", cache_dir=tmp_path, matte_fn=disc_matte(share),
                                  proxy_fn=no_proxy, out_root=tmp_path / "behind")
        assert not new.texts[0].matte and new.texts[0].blend == "difference"
        assert any(why in n for n in notes)


def test_word_across_a_cut_stays_in_front(tmp_path):
    plan = plan_with(tmp_path, [giant("APPEARED", 100, 20)])  # c001 ends at 112
    new, notes = apply_behind(plan, style="franz", cache_dir=tmp_path, matte_fn=disc_matte(0.3), proxy_fn=no_proxy,
                              out_root=tmp_path / "behind")
    assert not new.texts[0].matte and any("cut falls inside" in n for n in notes)


def test_a_failing_matte_never_blocks(tmp_path):
    def broken(*a):
        raise RuntimeError("vision unavailable")

    plan = plan_with(tmp_path, [giant("STRONGEST", 60, 12)])
    new, notes = apply_behind(plan, style="franz", cache_dir=tmp_path, matte_fn=broken, proxy_fn=no_proxy,
                              out_root=tmp_path / "behind")
    assert not new.texts[0].matte and any("no matte" in n for n in notes)


def test_stage_masks_links_into_public_and_drops_missing(tmp_path):
    texts = [giant("INDESTRUCTIBLE", 60, 15)]
    plan = plan_with(tmp_path, texts)
    new, _ = apply_behind(plan, style="franz", cache_dir=tmp_path, matte_fn=disc_matte(0.3), proxy_fn=no_proxy,
                          out_root=tmp_path / "behind")
    lost = giant("GONE", 200, 5).model_copy(update={"matte": "mattes/bmissing", "behind": "c003"})
    new = new.model_copy(update={"texts": [*new.texts, lost]})
    pub = tmp_path / "public"
    warn = stage_masks(new, pub, root=tmp_path / "behind")
    t = new.texts[0]
    assert (pub / t.matte / "f00060.png").exists() and (pub / t.matte / "f00074.png").exists()
    assert new.texts[1].matte == "" and new.texts[1].behind == "" and warn  # goes back in front


def test_disabled_style_changes_nothing(tmp_path):
    from edit_engine.captiondesign import load_caption_style

    st = load_caption_style("franz").model_copy(update={"behind": {"enabled": False}})
    plan = plan_with(tmp_path, [giant("INDESTRUCTIBLE", 60, 15)])
    new, notes = apply_behind(plan, style=st, cache_dir=tmp_path, matte_fn=disc_matte(0.3), proxy_fn=no_proxy,
                              out_root=tmp_path / "behind")
    assert new is plan and notes == []


def test_word_moves_up_when_the_subject_fills_the_bottom(tmp_path):
    def bottom_half(proxy, n, fps, rules, cache):
        m = np.zeros((n, MH, MW), np.uint8)
        m[:, MH // 2:, :] = 255  # shoulders and chest across the whole lower half
        return m, "person"

    plan = plan_with(tmp_path, [giant("INDESTRUCTIBLE", 60, 12)])
    new, notes = apply_behind(plan, style="franz", cache_dir=tmp_path, matte_fn=bottom_half, proxy_fn=no_proxy,
                              out_root=tmp_path / "behind")
    t = new.texts[0]
    assert t.matte and 0.3 <= t.y < 0.5, notes  # at the centre 46% would hide: raised until the subject covers less
    assert any("moved to y" in n for n in notes)


def test_auto_matte_prefers_a_clear_person_else_the_bigger_matte():
    from edit_engine.behind import pick_matte

    r = BehindRules(enabled=True)

    def stack(share):
        m = np.zeros((4, 100, 100), np.uint8)
        m[:, : int(share * 100), :] = 255
        return m

    called = []

    def subject(share):
        def fn():
            called.append(share)
            return stack(share)
        return fn

    assert pick_matte(stack(0.3), subject(0.5), r)[1] == "person" and not called  # live action: person wins outright
    assert pick_matte(stack(0.02), subject(0.4), r)[1] == "subject"  # anime: the person request barely fires
    assert pick_matte(stack(0.03), subject(0.0), r)[1] == "person"  # no subject lift either: the larger one
    assert pick_matte(None, subject(0.2), BehindRules(matte="subject"))[1] == "subject"

from edit_engine.reviewpage import END, START, add_ratings

PAGE = (
    "<html><body><main><article><video src=\"a.mp4\"></video>"
    "<div class=rate>Rating: <label><input type=radio name=r0> love</label>"
    " <label><input type=radio name=r0> ok</label></div></article></main></body></html>"
)


def test_old_radios_replaced_by_one_snippet():
    out = add_ratings(PAGE)
    assert "type=radio" not in out
    assert out.count(START) == 1 and out.count(END) == 1
    assert out.index(END) < out.index("</body>")
    assert "localStorage" in out


def test_idempotent():
    once = add_ratings(PAGE)
    assert add_ratings(once) == once


def test_page_without_body_tag():
    out = add_ratings("<div class=card><video src=x.mp4></video></div>")
    assert out.endswith(END)


def test_save_ratings_writes_page_file_and_log(tmp_path):
    import json

    from edit_engine.reviewpage import save_ratings

    page = tmp_path / "avant"
    page.mkdir()
    body = {"folder": "output/avant", "ratings": {"a.mp4": {"r": "love", "note": "más"}, "_overall": {"note": "ok"}}}
    out = save_ratings(page, body, tmp_path / "fb")
    rec = json.loads(out.read_text(encoding="utf-8"))
    assert rec["ratings"]["a.mp4"]["r"] == "love" and rec["folder"] == "output/avant"
    assert len((tmp_path / "fb" / "review_ratings.jsonl").read_text().splitlines()) == 1

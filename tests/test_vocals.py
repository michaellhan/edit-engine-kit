from edit_engine.transcribe import Transcript, TSegment, TWord
from edit_engine.vocals import inside, overlap, scale_ranges, vocal_lines


def test_vocal_lines_merge_words_and_drop_hallucinations():
    tr = Transcript(path="m.wav", segments=[TSegment(text="all eyes on us", start=1.0, end=2.4),
                                            TSegment(text="hey", start=5.0, end=5.3), TSegment(text="Thank you.", start=50.0, end=51.0)],
                    words=[TWord(text="all", start=1.0, end=1.2), TWord(text="eyes", start=1.3, end=1.6),
                           TWord(text="on", start=1.7, end=1.8), TWord(text="us", start=1.9, end=2.4),
                           TWord(text="hey", start=5.0, end=5.3),
                           TWord(text="Thank", start=50.0, end=50.4), TWord(text="you.", start=50.5, end=51.0)])
    lines = vocal_lines(tr)
    assert [t for *_, t in lines] == ["all eyes on us", "hey"]
    assert lines[0][0] < 1.0 and lines[0][1] > 2.4
    assert inside(lines, 1.8) and not inside(lines, 3.0)
    assert overlap(lines, 0.0, 10.0) > 2.0
    assert scale_ranges(lines, 2.0)[1][0] == round(lines[1][0] * 2, 3)

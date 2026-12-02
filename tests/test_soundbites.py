"""Soundbite candidates on synthetic speech with known word/sentence timing (mocked whisper output)."""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from edit_engine import soundbites as sb
from edit_engine.ai.gemini import GeminiClient
from edit_engine.ai.soundbites import BiteRatings, rate_soundbites
from edit_engine.transcribe import Transcript, TSegment, TWord, from_whisper

SR = 16000
SENTENCES = [
    "Palantir builds the software that the west depends on.",
    "We win.",  # too short alone (< 1.2 s)
    "Um, our adversaries should be afraid, and they are.",
    "Nobody else will build this, so we did!",
    "Why would anyone do that?",
]


def _speech(rng: np.random.Generator, dur: float) -> np.ndarray:
    """A speech-like word: voiced buzz + band noise with a syllable envelope (~-20 dBFS)."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f0 = 110 + 30 * rng.random()
    buzz = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 12))
    noise = np.convolve(rng.standard_normal(n), np.ones(4) / 4, mode="same")
    syll = 0.6 + 0.4 * np.sin(2 * np.pi * (3.5 + rng.random()) * t + rng.random() * 6) ** 2
    att = np.minimum(1, np.minimum(t / 0.015, (dur - t) / 0.02))
    x = (0.6 * buzz / 6 + 0.25 * noise) * syll * np.clip(att, 0, 1)
    return 0.12 * x / (np.sqrt(np.mean(x**2)) * 3 + 1e-9)


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    """Writes the speech wav; returns (path, truth, transcript). truth: per sentence (onset, offset, words)."""
    rng = np.random.default_rng(3)
    root = tmp_path_factory.mktemp("speech")
    audio = [np.zeros(int(0.8 * SR))]
    t = 0.8
    truth, words = [], []
    gaps = [0.7, 0.55, 0.9, 0.65]
    for si, sent in enumerate(SENTENCES):
        if si == 3:  # an audible breath 300 ms long, ending 150 ms before the sentence
            breath = 0.006 * np.convolve(rng.standard_normal(int(0.3 * SR)), np.ones(8) / 8, mode="same")
            audio[-1] = audio[-1].copy()
            audio[-1][-int(0.45 * SR):-int(0.15 * SR)] += breath * np.hanning(len(breath))
        onset = t
        toks = sent.split()
        sw = []
        for wi, tok in enumerate(toks):
            d = 0.18 + 0.05 * len(tok.strip(",.!?")) ** 0.8
            seg = _speech(rng, d)
            if tok.rstrip(",.!?").lower() == "software":  # a stop closure (40 ms dip) inside a word
                seg[int(0.1 * SR): int(0.14 * SR)] *= 0.02
            audio.append(seg)
            # Whisper-like timing error: up to +-90 ms on each edge.
            ws = t + rng.uniform(-0.09, 0.09)
            we = t + d + rng.uniform(-0.09, 0.09)
            sw.append(TWord(text=tok, start=round(ws, 3), end=round(max(we, ws + 0.05), 3), prob=0.95))
            t += d
            if wi < len(toks) - 1:
                g = 0.12 if tok.endswith(",") else rng.uniform(0.03, 0.07)
                audio.append(np.zeros(int(g * SR)))
                t += int(g * SR) / SR
        truth.append((onset, t, sw))
        words.extend(sw)
        if si < len(gaps):
            audio.append(np.zeros(int(gaps[si] * SR)))
            t += int(gaps[si] * SR) / SR
    audio.append(np.zeros(int(0.8 * SR)))
    x = np.concatenate(audio)
    x = x + 10 ** (-62 / 20) * rng.standard_normal(len(x))  # noise floor
    path = root / "karp_test.wav"
    sf.write(path, x.astype(np.float32), SR, subtype="FLOAT")
    segs = [TSegment(text=s, start=tr[2][0].start, end=tr[2][-1].end) for s, tr in zip(SENTENCES, truth, strict=True)]
    tr = Transcript(path=str(path), language="en", segments=segs, words=words)
    return path, truth, tr


@pytest.fixture(scope="module")
def bites(synth, tmp_path_factory):
    _, _, tr = synth
    return sb.extract_soundbites(tr, cache_dir=tmp_path_factory.mktemp("env"), keywords=("palantir",))


def _sentence_of(b: sb.Soundbite, truth) -> tuple[int, int]:
    first = next(i for i, (_, _, ws) in enumerate(truth) if b.words[0] in ws)
    last = next(i for i, (_, _, ws) in enumerate(truth) if b.words[-1] in ws)
    return first, last


def test_whole_sentences_found_with_clean_edges(synth, bites):
    _, truth, _ = synth
    texts = {b.text for b in bites}
    assert SENTENCES[0] in texts
    assert "our adversaries should be afraid, and they are." in texts  # leading "Um," dropped
    assert SENTENCES[3] in texts
    assert "We win." not in texts  # 0.6 s alone is below MIN_S
    for b in bites:
        i, j = _sentence_of(b, truth)
        first_word_true = truth[i][0] if b.words[0] is truth[i][2][0] else None
        last_word_true = truth[j][1] if b.words[-1] is truth[j][2][-1] else None
        if first_word_true is not None:
            assert b.start <= first_word_true + 0.003, (b.text, b.start, first_word_true)  # never clips
            assert first_word_true - b.start <= 0.08, (b.text, b.start, first_word_true)  # tight
            if i > 0:
                assert b.start >= truth[i - 1][1], b.text  # never includes the previous sentence
        if last_word_true is not None:
            assert b.end >= last_word_true - 0.003, (b.text, b.end, last_word_true)
            assert b.end - last_word_true <= 0.12, (b.text, b.end, last_word_true)
            if j + 1 < len(truth):
                assert b.end <= truth[j + 1][0], b.text
        assert sb.MIN_S <= b.duration <= sb.MAX_S
        assert 0 <= b.quotability <= 1 and 0 <= b.intensity <= 1


def test_dropped_filler_cut_lands_in_the_gap_after_it(synth, bites):
    _, truth, _ = synth
    b = next(b for b in bites if b.text.startswith("our adversaries"))
    um_end = truth[2][0] + 0.18 + 0.05 * 2**0.8  # synthetic "Um," duration
    our_onset = um_end + 0.12
    assert um_end <= b.start <= our_onset


def test_breath_before_sentence_excluded(synth, bites):
    _, truth, _ = synth
    b = next(b for b in bites if b.text == SENTENCES[3])
    breath_end = truth[3][0] - 0.15
    assert b.start >= breath_end - 0.01


def test_stop_closure_is_not_a_boundary(synth, bites):
    # The dip inside "software" must not end or start a soundbite (there is no word boundary there).
    for b in bites:
        assert not b.text.endswith("soft")


def test_ids_stable_and_absolute(synth, bites, tmp_path):
    _, _, tr = synth
    again = sb.extract_soundbites(tr, cache_dir=tmp_path)
    assert [b.id for b in again] == [b.id for b in bites]
    assert all(b.id.startswith("karp_test-") for b in bites)
    assert [(b.start, b.end) for b in again] == [(b.start, b.end) for b in bites]
    assert bites == sorted(bites, key=lambda b: (b.start, b.end))


def test_top_soundbites_no_overlap(bites):
    top = sb.top_soundbites(bites, n=10, max_overlap=0.0)
    for a in top:
        for c in top:
            if a is not c:
                assert sb.overlap(a, c) == 0.0
    assert top[0].score >= top[-1].score


def test_question_scores_below_statement(bites):
    q = next(b for b in bites if b.text == SENTENCES[4])
    s = next(b for b in bites if b.text == SENTENCES[0])
    assert s.quotability > q.quotability


def test_streaming_envelope_matches_in_memory(synth, tmp_path):
    path, _, _ = synth
    x, sr = sf.read(path)
    a = sb.rms_envelope_db(path, cache_dir=tmp_path)
    b = sb.envelope_from_array(x, sr)
    m = min(len(a), len(b))
    assert abs(len(a) - len(b)) <= 1
    assert np.max(np.abs(a[:m] - b[:m])) < 0.5
    assert (tmp_path / next(p.name for p in tmp_path.iterdir() if p.suffix == ".npy")).exists()


def test_to_dialogue(bites):
    d = sb.to_dialogue(bites[0], 12, duck_db=-10)
    assert (d.src_start, d.src_end, d.at_frame, d.duck_db) == (bites[0].start, bites[0].end, 12, -10)


def test_gemini_rating_blends_and_falls_back(bites, tmp_path):
    seen = []

    def transport(model, prompt, images, schema, temperature):
        ids = [line.split(" | ")[0] for line in prompt.splitlines() if " | " in line and line[:1] != "C"]
        seen.append(ids)
        body = {"ratings": [{"id": i, "quotability": 1.0, "intensity": 0.5, "theme": "test",
                             "interviewer": i == ids[0]} for i in ids]}
        assert schema is BiteRatings
        return BiteRatings.model_validate(body).model_dump_json(), (10, 10)

    copies = [b.model_copy(deep=True) for b in bites]
    client = GeminiClient(api_key=None, models={"analysis": "m"}, cache_dir=tmp_path, transport=transport)
    n = rate_soundbites(copies, client, topic="Palantir", limit=5)
    assert n == len(seen[0]) <= 5
    rated = [b for b in copies if b.rated_by == "gemini"]
    assert len(rated) == n and all(b.theme == "test" for b in rated)
    assert client.usage.calls == 1
    offline = GeminiClient(api_key=None, models={"analysis": "m"}, cache_dir=tmp_path)
    assert rate_soundbites([b.model_copy() for b in bites], offline, topic="x") == 0


def test_from_whisper_offsets_and_cleans():
    res = {"language": "en", "segments": [
        {"start": 0.0, "end": 2.0, "text": " Hello world.", "avg_logprob": -0.2, "no_speech_prob": 0.01,
         "words": [{"word": " Hello", "start": 0.1, "end": 0.5, "probability": 0.9},
                   {"word": " world.", "start": 0.6, "end": 1.1, "probability": 0.8},
                   {"word": " ", "start": 1.1, "end": 1.2, "probability": 0.1}]},
        {"start": 2.0, "end": 2.5, "text": "  ", "words": []},
    ]}
    tr = from_whisper(res, path="x.mp4", offset=30.0, end=60.0, model="m")
    assert [w.text for w in tr.words] == ["Hello", "world."]
    assert tr.words[0].start == pytest.approx(30.1) and tr.words[1].end == pytest.approx(31.1)
    assert len(tr.segments) == 1 and tr.text == "Hello world."


def test_transcript_roundtrip(synth):
    _, _, tr = synth
    assert Transcript.model_validate_json(tr.model_dump_json()) == tr



def test_translation_becomes_english_captions(bites, tmp_path):
    from edit_engine.ai.soundbites import BiteTranslations, translate_soundbites
    from edit_engine.compiler import SoundbiteRef, truncate_soundbite

    def transport(model, prompt, images, schema, temperature):
        assert schema is BiteTranslations
        ids = [line.split(" | ")[0] for line in prompt.splitlines() if " | " in line and line[:1] != "L"]
        body = {"translations": [{"id": i, "english": "  Let's go,   Liebe!  Unite! "} for i in ids]}
        return BiteTranslations.model_validate(body).model_dump_json(), (10, 10)

    copies = [b.model_copy(deep=True) for b in bites]
    client = GeminiClient(api_key=None, models={"analysis": "m"}, cache_dir=tmp_path, transport=transport)
    assert translate_soundbites(copies, client, topic="anime", top=2) == 2
    best = max(copies, key=lambda b: b.score)
    assert best.translation == "Let's go, Liebe! Unite!"
    ref = SoundbiteRef(id="x", path="p", start=10.0, end=12.0, text="行くぞリーベ! ユナイト!",
                       words=[("行くぞ", 10.0, 10.5), ("リーベ!", 10.5, 11.0), ("ユナイト!", 11.2, 12.0)],
                       translation=best.translation)
    cap = ref.caption_words()
    assert [w for w, _ in cap] == ["Let's", "go,", "Liebe!", "Unite!"] and cap[0][1] == 10.0 and cap[-1][1] < 12.0
    cut = truncate_soundbite(ref, 1)
    assert cut.translation.endswith("-") and len(cut.translation.split()) < 4
    assert SoundbiteRef(id="y", path="p", start=0, end=1, words=[("hi", 0.0, 0.5)], text="hi").caption_words() == [
        ("hi", 0.0)]


@pytest.fixture(scope="module")
def three_words():
    """Words A [0.5, 0.9], B [1.05, 1.4], C [1.52, 1.92] (true sound) with whisper-like timing errors (B's end
    0.07 s early, C's start 0.06 s late): (envelope, whisper words)."""
    rng = np.random.default_rng(11)
    parts, t = [], 0.0
    for a, b in [(0.5, 0.9), (1.05, 1.4), (1.52, 1.92)]:
        parts += [np.zeros(int(round((a - t) * SR))), _speech(rng, b - a)]
        t = b
    x = np.concatenate([*parts, np.zeros(int(0.5 * SR))])
    words = [("go", 0.52, 0.86), ("now,", 1.08, 1.33), ("then", 1.58, 1.95)]
    return sb.envelope_from_array(x, SR), words


def test_clean_span_never_cuts_a_word_in_half(three_words):
    env, words = three_words
    # A hand-set end 80 ms into C (C's middle is later): pulled back into the gap, B kept whole.
    s, e = sb.clean_span(env, words, 0.45, 1.6)
    assert 1.40 <= e <= 1.52 and s == 0.45
    # A hand-set end 40 ms before B's real decay: pushed out to it, still before C.
    assert 1.40 <= sb.clean_span(env, words, 0.45, 1.36)[1] <= 1.52


def test_clean_span_fit_hugs_the_words_and_a_tail_stops_at_the_next_word(three_words):
    env, words = three_words
    s, e = sb.clean_span(env, words, 0.4, 1.5, fit=True)
    assert 0.40 <= s <= 0.50 and 1.40 <= e <= 1.47  # tight: B's decay + a few ms, not half the gap
    # whisper end + 0.45 s would reach 1.78, deep into C: stopped where C's sound starts
    assert 1.40 <= sb.clean_span(env, words, 0.4, 1.5, fit=True, tail=0.45)[1] <= 1.52
    # "now" skipped: the fit ends after A, and B (a neighbour now) is not cut into
    assert 0.90 <= sb.clean_span(env, words, 0.4, 1.5, fit=True, tail=0.45, skip={"now"})[1] <= 1.05


def test_clean_span_keeps_a_soft_first_word_with_no_onset_before_it():
    """A noise bed runs straight into a short first word, so the first rising edge is the SECOND word's onset
    (the vinland intro lost "You're" this way): the cut still starts at the first word."""
    rng = np.random.default_rng(5)
    bed = _speech(rng, 0.5)
    x = np.concatenate([bed, _speech(rng, 0.2), np.zeros(int(0.08 * SR)), _speech(rng, 0.42), np.zeros(int(0.6 * SR))])
    env = sb.envelope_from_array(x, SR)
    words = [("you're", 0.50, 0.68), ("free", 0.80, 1.18)]
    s, e = sb.clean_span(env, words, 0.50, 1.18, fit=True)
    assert s <= 0.50 and e >= 1.18


def test_clean_span_fit_holds_stay_inside_the_window(three_words):
    env, words = three_words
    # a 0.6 s lead from "now" (1.08) would reach 0.48, past the window start 0.95; a word edge may, a hold not
    s, _e = sb.clean_span(env, words, 0.95, 1.5, fit=True, lead=0.6)
    assert 0.95 <= s <= 1.05


def test_settle_stretched_moves_a_word_whisper_stretched_over_silence_to_its_onset():
    """The Batman card: fight noise, a second of silence, then "I'm vengeance". Whisper stretched "I'm" back over
    the silence (it ran from the noise to the next word), so its middle fell before the span and the card lost
    it. Settled, "I'm" starts at its own onset, and a fit hugs the real line."""
    rng = np.random.default_rng(7)
    x = np.concatenate([_speech(rng, 0.4), np.zeros(int(1.1 * SR)), _speech(rng, 0.22), np.zeros(int(0.03 * SR)),
                        _speech(rng, 0.42), np.zeros(int(0.6 * SR))])
    env = sb.envelope_from_array(x, SR)
    words = [("I'm", 0.30, 1.78), ("vengeance.", 1.78, 2.17)]
    (t0, s0, e0), (t1, s1, e1) = sb.settle_stretched(env, words)
    assert 1.40 <= s0 <= 1.51 and e0 == 1.78 and (t1, s1, e1) == words[1]
    s, e = sb.clean_span(env, sb.settle_stretched(env, words), 1.2, 2.4, fit=True)
    assert 1.40 <= s <= 1.51 and e >= 2.17


def test_settle_stretched_leaves_ordinary_and_held_words_alone(three_words):
    env, words = three_words
    assert sb.settle_stretched(env, words) == words  # short words: untouched
    rng = np.random.default_rng(3)
    held = sb.envelope_from_array(np.concatenate([np.zeros(int(0.5 * SR)), _speech(rng, 1.3),
                                                  np.zeros(int(0.5 * SR))]), SR)
    assert sb.settle_stretched(held, [("noooo", 0.48, 1.82)]) == [("noooo", 0.48, 1.82)]  # one held sound


def test_clean_span_keeps_a_last_word_begun_inside_the_window():
    """lee-kuan-yew: whisper put "spilled." at 92.96-93.44 with the window ending at 93.10, so its midpoint fell
    outside and the intro was cut at its onset. A line-closing word begun inside the window is said whole; a
    run-on word ('and') in the same place is still left out."""
    rng = np.random.default_rng(13)
    x = np.concatenate([np.zeros(int(0.5 * SR)), _speech(rng, 0.4), np.zeros(int(0.12 * SR)), _speech(rng, 0.45),
                        np.zeros(int(0.4 * SR)), _speech(rng, 0.3), np.zeros(int(0.5 * SR))])
    env = sb.envelope_from_array(x, SR)  # A 0.50-0.90, B 1.02-1.47, C 1.87-2.17
    words = [("blood", 0.52, 0.88), ("spilled.", 1.04, 1.52), ("There", 1.90, 2.2)]
    s, e = sb.clean_span(env, words, 0.4, 1.2, fit=True)
    assert 1.47 <= e < 1.87 and s <= 0.52
    run_on = [("blood", 0.52, 0.88), ("and", 1.04, 1.52), ("there", 1.60, 2.2)]
    assert sb.clean_span(env, run_on, 0.4, 1.2, fit=True)[1] < 1.02


def test_clean_span_in_unbroken_sound_never_cuts_before_whisper_ends_the_last_word():
    """avdija: a loud studio under "not scared of anybody and": the quietest point "between" anybody and and was a
    dip inside "anybody", 0.14 s before whisper's end of it. The cut stays at whisper's boundary or later."""
    rng = np.random.default_rng(17)
    x = _speech(rng, 2.6)
    x[int(1.31 * SR):int(1.37 * SR)] *= 0.05  # a stop closure inside the last word
    env = sb.envelope_from_array(x, SR)
    words = [("of", 0.70, 0.95), ("anybody", 0.95, 1.45), ("and", 1.45, 1.80), ("you", 1.80, 2.1)]
    _s, e = sb.clean_span(env, words, 0.6, 1.6, fit=True)
    assert e >= 1.45 - sb.WHISPER_EDGE_S - 1e-6


def test_clean_span_hand_set_edges_never_land_on_a_word_whisper_missed():
    """kill-bill: whisper returned "...right where" without "you are", so no next word bounded the hand-set end
    and it split "you". A hand-set edge on untranscribed voiced sound moves into the quiet before (after) it."""
    rng = np.random.default_rng(23)
    # sound: X [0.10, 0.35] (missed), A [0.6, 0.95], B [1.1, 1.45], Y [1.7, 1.95] (missed), Z [2.2, 2.6] (missed)
    parts, t = [], 0.0
    for a, b in [(0.10, 0.35), (0.6, 0.95), (1.1, 1.45), (1.7, 1.95), (2.2, 2.6)]:
        parts += [np.zeros(int(round((a - t) * SR))), _speech(rng, b - a)]
        t = b
    env = sb.envelope_from_array(np.concatenate([*parts, np.zeros(int(0.5 * SR))]), SR)
    words = [("stay", 0.62, 0.93), ("where", 1.12, 1.43)]
    report: list[str] = []
    s, e = sb.clean_span(env, words, 0.25, 1.82, report=report)
    assert 1.45 <= e <= 1.70 and 0.35 <= s <= 0.60  # B whole, Y left out; X left out, A whole
    assert len(report) == 2 and "1.82" in report[0]
    # an end in the quiet after B (or before Y's onset) stays where it was written, with nothing reported
    report.clear()
    assert sb.clean_span(env, words, 0.5, 1.6, report=report) == (0.5, 1.6) and not report
    # fit spans already hug the transcribed words: unchanged
    assert sb.clean_span(env, words, 0.25, 1.82, fit=True)[1] <= 1.6


def test_voice_envelope_measures_the_span_on_the_isolated_voice(monkeypatch, tmp_path):
    """Under a crowd the mix never falls quiet; the voice envelope replaces the span with the isolated voice's."""
    import edit_engine.voice as voice

    rng = np.random.default_rng(19)
    mix = _speech(rng, 6.0)  # the crowd: loud everywhere
    env = sb.envelope_from_array(mix, SR)
    calls = []

    def fake(path, start, duration, cache_dir, *, sr, info=None):
        calls.append((start, duration, sr))
        n = int(round(duration * sr))
        y = np.zeros(n, np.float32)
        y[: int(0.8 * sr)] = 0.3 * np.random.default_rng(1).standard_normal(int(0.8 * sr))  # the words, then quiet
        return y

    monkeypatch.setattr(voice, "isolated_voice", fake)
    out = sb.voice_envelope(env, tmp_path / "x.mp4", 2.6, 3.0, tmp_path)
    assert len(out) == len(env) and calls and calls[0][2] == sb.ENV_SR
    i = sb._idx(0.5, len(env))  # the replaced window starts at 0.1 s; the words fill its first 0.8 s
    j = sb._idx(4.0, len(env))  # past the words: the voice is silent there, the mix was loud
    assert out[i] > out[j] + 30 and env[j] > out[j] + 30
    assert np.array_equal(out[:sb._idx(0.05, len(env))], env[:sb._idx(0.05, len(env))])
    monkeypatch.setattr(voice, "isolated_voice", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no demucs")))
    assert np.array_equal(sb.voice_envelope(env, tmp_path / "x.mp4", 2.6, 3.0, tmp_path), env)  # falls back


def test_extracted_bite_never_ends_before_whisper_ends_its_last_word(tmp_path):
    """F1 (2026-11-30): under a trailer's score the mix never fell quiet, and the measured end of "...A thousand
    times." landed 0.09 s before whisper's end of "times.", so the intro's last word was clipped. A bite's edges
    only ever widen whisper's words (as clean_span's do)."""
    rng = np.random.default_rng(5)
    toks = ["I", "will", "take", "that", "life,", "man.", "A", "thousand", "times."]
    t, words, audio = 0.6, [], [np.zeros(int(0.6 * SR))]
    for tok in toks:
        d = 0.18 + 0.05 * len(tok.strip(",.")) ** 0.8
        audio.append(_speech(rng, d))
        words.append(TWord(text=tok, start=round(t, 3), end=round(t + d, 3), prob=0.95))
        t += d + 0.05
        audio.append(np.zeros(int(0.05 * SR)))
    words[-1] = words[-1].model_copy(update={"end": round(words[-1].end + 0.3, 3)})  # whisper runs late
    audio.append(np.zeros(int(2.0 * SR)))
    x = np.concatenate(audio)
    x = x + 10 ** (-62 / 20) * rng.standard_normal(len(x))
    path = tmp_path / "f1.wav"
    sf.write(path, x.astype(np.float32), SR, subtype="FLOAT")
    tr = Transcript(path=str(path), language="en", segments=[TSegment(text=" ".join(toks), start=words[0].start,
                                                                       end=words[-1].end)], words=words)
    got = [b for b in sb.extract_soundbites(tr, cache_dir=tmp_path) if b.text.endswith("times.")]
    assert got and all(b.end >= words[-1].end for b in got)
    assert all(b.start <= b.words[0].start for b in got)

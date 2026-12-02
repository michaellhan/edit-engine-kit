"""Machine-wide Gemini ledger: thinking tokens counted, every billed request logged, daily cap across clients."""

from __future__ import annotations

import json
import threading

import pytest
from pydantic import BaseModel

from edit_engine.ai.gemini import BudgetExceeded, DailyCapReached, GeminiClient, GeminiUnavailable
from edit_engine.ai.ledger import Ledger, estimate_usd, parse_prices, report

MODELS = {"analysis": "flash", "director": "neon", "critic": "neon"}
PRICES = {"flash": (1.0, 4.0), "neon": (5.0, 25.0)}


class Answer(BaseModel):
    text: str


def _client(tmp_path, ledger, transport, **kw):
    return GeminiClient(None, dict(MODELS), tmp_path / "cache", transport=transport, ledger=ledger, retries=0, **kw)


def _lines(ledger: Ledger) -> list[dict]:
    return [json.loads(x) for f in sorted(ledger.dir.glob("*.jsonl")) for x in f.read_text().splitlines()]


def test_estimate_counts_thinking_as_output_and_halves_flex():
    assert estimate_usd("neon", 1_000_000, 0, 0, prices=PRICES) == pytest.approx(5.0)
    assert estimate_usd("neon", 0, 100_000, 900_000, prices=PRICES) == pytest.approx(25.0)
    assert estimate_usd("neon", 1_000_000, 0, 0, tier="flex", prices=PRICES) == pytest.approx(2.5)
    # an unlisted model is priced like the dearest listed one, so the cap errs safe
    assert estimate_usd("mystery", 1_000_000, 0, 0, prices=PRICES) == pytest.approx(5.0)


def test_parse_prices():
    assert parse_prices(" a=1/2 , b=0.5/3.5 ") == {"a": (1.0, 2.0), "b": (0.5, 3.5)}
    with pytest.raises(ValueError):
        parse_prices("a=cheap")


def test_every_request_is_logged_with_thinking_tokens(tmp_path):
    ledger = Ledger(tmp_path / "ledger", prices=PRICES)
    c = _client(tmp_path, ledger, lambda *a: (json.dumps({"text": "hi"}), (1000, 100, 4000)))
    c.generate("director", "design", Answer)
    c.generate("director", "design", Answer)  # cached: free, not logged
    [e] = _lines(ledger)
    assert (e["model"], e["role"], e["status"], e["in"], e["out"], e["think"]) == ("neon", "director", "ok",
                                                                                      1000, 100, 4000)
    assert e["usd"] == pytest.approx((1000 * 5 + 4100 * 25) / 1e6)
    assert c.usage.thoughts_tokens == 4000 and c.usage.to_dict()["usd_estimate"] == pytest.approx(e["usd"], abs=1e-4)


def test_invalid_answer_is_still_billed_and_failures_are_logged(tmp_path):
    ledger = Ledger(tmp_path / "ledger", prices=PRICES)

    class Down(Exception):
        code = 503

    answers = iter([("not json", (500, 50, 0))])

    def transport(*a):
        try:
            return next(answers)
        except StopIteration:
            raise Down("unavailable") from None

    c = _client(tmp_path, ledger, transport)
    with pytest.raises(GeminiUnavailable):
        c.generate("analysis", "tag", Answer)
    with pytest.raises(GeminiUnavailable):
        c.generate("analysis", "tag again", Answer)
    ok, err = _lines(ledger)
    assert ok["status"] == "ok" and ok["in"] == 500  # the bad answer cost tokens
    assert err["status"] == "error" and "Down" in err["error"] and err["usd"] == 0
    assert ledger.today().requests == 2 and ledger.today().errors == 1


def test_daily_cap_is_shared_by_separate_clients(tmp_path):
    """Two jobs (two clients, as two processes would have) share one cap through the ledger files."""
    d = tmp_path / "ledger"
    pricey = lambda *a: (json.dumps({"text": "x"}), (1_000_000, 0, 0))  # noqa: E731 - $5 per neon call
    a = _client(tmp_path / "a", Ledger(d, daily_usd=12, prices=PRICES), pricey)
    b = _client(tmp_path / "b", Ledger(d, daily_usd=12, prices=PRICES), pricey)
    a.generate("director", "1", Answer)
    b.generate("director", "2", Answer)
    a.generate("director", "3", Answer)  # $10 spent < $12: still allowed, now $15
    with pytest.raises(DailyCapReached) as exc:
        b.generate("director", "4", Answer)
    assert isinstance(exc.value, BudgetExceeded)  # every caller's fallback path already handles it
    assert "EDIT_ENGINE_GEMINI_DAILY_USD" in str(exc.value)
    assert len(_lines(a.ledger)) == 3  # the refused call never went out


def test_cached_answers_stay_free_past_the_cap(tmp_path):
    d = tmp_path / "ledger"
    c = _client(tmp_path, Ledger(d, daily_usd=1, prices=PRICES), lambda *a: (json.dumps({"text": "x"}),
                                                                             (1_000_000, 0, 0)))
    c.generate("director", "p", Answer)
    assert c.generate("director", "p", Answer).text == "x"
    with pytest.raises(DailyCapReached):
        c.generate("director", "new", Answer)


def test_no_cap_when_zero(tmp_path):
    c = _client(tmp_path, Ledger(tmp_path / "l", daily_usd=0, prices=PRICES),
                lambda *a: (json.dumps({"text": "x"}), (10_000_000, 0, 0)))
    for i in range(3):
        c.generate("director", str(i), Answer)


def test_concurrent_writers_keep_whole_lines(tmp_path):
    ledger = Ledger(tmp_path / "l", prices=PRICES)

    def work():
        for _ in range(50):
            ledger.record(model="flash", role="analysis", tier=None, status="ok", prompt_tokens=10)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(_lines(ledger)) == 200 and ledger.today().requests == 200


def test_report_breaks_down_by_model_and_command(tmp_path):
    ledger = Ledger(tmp_path / "l", prices=PRICES)
    ledger.record(model="neon", role="director", tier="flex", status="ok", prompt_tokens=1000, thoughts_tokens=500)
    ledger.record(model="flash", role="critic", task="judge", tier=None, status="error", error="Timeout")
    out = report(tmp_path / "l", days=1, daily_usd=20)
    assert "neon (flex)" in out and "flash (standard)" in out and "judge" in out and "left today" in out
    assert "no requests recorded" in report(tmp_path / "empty", days=3)


class _Capped(Exception):
    code = 429


CAP_MSG = ("429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'Your billing account has exceeded its monthly "
           "spending cap. Please go to AI Studio at https://ai.studio/billing to manage your project spend cap.'}}")


def test_google_spending_cap_is_not_retried_and_skips_calls_machine_wide(tmp_path, monkeypatch):
    """2026-11-29: 4,888 requests failed against Google's monthly cap, each retried with backoff, so every job slept
    in its slot. The first refusal now ends that call and every client on the machine skips for a few minutes."""
    from edit_engine.ai import gemini, ledger as ledger_mod
    from edit_engine.ai.gemini import SpendingCapReached

    sleeps = []
    monkeypatch.setattr(gemini.time, "sleep", sleeps.append)
    d = tmp_path / "ledger"
    calls = []

    def capped(*a):
        calls.append(a[0])
        raise _Capped(CAP_MSG)

    a = GeminiClient(None, dict(MODELS), tmp_path / "a", transport=capped, ledger=Ledger(d, prices=PRICES),
                     retries=2, flex_models={"neon"})
    with pytest.raises(SpendingCapReached) as exc:
        a.generate("director", "design", Answer)
    assert isinstance(exc.value, BudgetExceeded)  # every caller's fallback path already handles it
    assert calls == ["neon"] and sleeps == []  # no standard-tier retry, no backoff, no model fallback
    assert "ai.studio/billing" in str(exc.value) and a.blocked()

    # another job (its own client, sharing the machine's ledger dir) skips without sending anything
    b = _client(tmp_path / "b", Ledger(d, prices=PRICES), capped)
    with pytest.raises(SpendingCapReached):
        b.generate("analysis", "tag", Answer)
    assert calls == ["neon"] and len(_lines(b.ledger)) == 1

    # a few minutes later one call tries again; the cap was raised, so it goes through
    monkeypatch.setattr(ledger_mod, "SPENDING_CAP_RETRY_S", -1)
    c = _client(tmp_path / "c", Ledger(d, prices=PRICES), lambda *x: (json.dumps({"text": "ok"}), (10, 1, 0)))
    assert c.blocked() is None and c.generate("analysis", "tag", Answer).text == "ok"


def test_spending_cap_without_a_ledger_is_remembered_by_the_client(tmp_path):
    from edit_engine.ai.gemini import SpendingCapReached

    calls = []

    def capped(*a):
        calls.append(1)
        raise _Capped(CAP_MSG)

    c = _client(tmp_path, None, capped)
    for p in ("1", "2", "3"):
        with pytest.raises(SpendingCapReached):
            c.generate("analysis", p, Answer)
    assert calls == [1]


def test_other_429s_still_retry(tmp_path, monkeypatch):
    """A per-minute rate limit (429 without the spending cap) is worth the backoff retry, as before."""
    from edit_engine.ai import gemini

    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    calls = []

    def limited(*a):
        calls.append(1)
        if len(calls) < 2:
            raise _Capped("429 RESOURCE_EXHAUSTED. Quota exceeded for requests per minute")
        return json.dumps({"text": "ok"}), (10, 1, 0)

    c = GeminiClient(None, dict(MODELS), tmp_path / "c", transport=limited, retries=2)
    assert c.generate("analysis", "tag", Answer).text == "ok" and len(calls) == 2

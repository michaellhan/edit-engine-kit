"""Machine-wide record of every real Gemini request, and a daily spend cap shared by every process.

Each request the API answers (or refuses) is one JSON line in work/gemini_ledger/<YYYY-MM-DD>.jsonl: model,
role, tier, prompt / output / thinking tokens and an estimated cost. Every command and every session on this
Mac writes to the same files, so the daily cap (EDIT_ENGINE_GEMINI_DAILY_USD) holds across parallel jobs; a
per-job budget alone did not (two days of create / judge / remake runs spent $200+ while each job stayed
under its own cap). `edit-engine gemini-spend` reports it.

Costs are estimates from PRICES (USD per 1M tokens, thinking billed as output; GEMINI_PRICES overrides).
The real bill is in Google AI Studio / Cloud Billing. Requests that fail are logged with zero tokens: a
timed-out reasoning call may still be billed for its thinking, so the estimate can only run low there.
"""

from __future__ import annotations

import fcntl
import json
import os
import sys
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

# USD per 1M tokens (input, output incl. thinking), standard tier, as published 2026-11 (ai.google.dev and
# Vertex pricing disagree; the higher figure is used). Flex is half. A model not listed is priced like the
# dearest listed one, so the cap errs on the safe side.
PRICES: dict[str, tuple[float, float]] = {
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-4-neon": (5.40, 27.00),
}
FLEX_DISCOUNT = 0.5


def parse_prices(spec: str) -> dict[str, tuple[float, float]]:
    """'gemini-4-neon=5.4/27, gemini-3.8-flash=0.75/3.75' -> {model: (in, out)}."""
    out: dict[str, tuple[float, float]] = {}
    for item in filter(None, (p.strip() for p in spec.split(","))):
        model, _, pair = item.partition("=")
        inp, _, outp = pair.partition("/")
        try:
            out[model.strip()] = (float(inp), float(outp))
        except ValueError:
            raise ValueError(f"GEMINI_PRICES: bad entry {item!r} (want model=in/out USD per 1M tokens)") from None
    return out


def estimate_usd(model: str, prompt_tokens: int, output_tokens: int, thoughts_tokens: int = 0,
                 tier: str | None = None, prices: dict[str, tuple[float, float]] | None = None) -> float:
    table = prices or PRICES
    pin, pout = table.get(model) or max(table.values(), key=lambda p: p[1])
    usd = (prompt_tokens * pin + (output_tokens + thoughts_tokens) * pout) / 1e6
    return usd * (FLEX_DISCOUNT if tier == "flex" else 1.0)


def _command() -> str:
    """'edit-engine create', 'python -m edit_engine.ai.judgecal', ... (program + subcommand, no paths)."""
    prog = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "python"
    sub = next((a for a in sys.argv[1:] if not a.startswith("-")), "")
    return f"{prog} {Path(sub).name if '/' in sub else sub}".strip()[:80]


@dataclass
class DayTotals:
    requests: int = 0
    errors: int = 0
    usd: float = 0.0


class Ledger:
    def __init__(self, directory: Path, daily_usd: float = 0.0,
                 prices: dict[str, tuple[float, float]] | None = None):
        self.dir = directory
        self.daily_usd = daily_usd  # 0 = no cap
        self.prices = {**PRICES, **(prices or {})}
        self.command = _command()
        self._lock = threading.Lock()
        self._day: str | None = None
        self._offset = 0
        self._totals = DayTotals()

    def _file(self, day: str) -> Path:
        return self.dir / f"{day}.jsonl"

    def record(self, *, model: str, role: str, tier: str | None, status: str, prompt_tokens: int = 0,
               output_tokens: int = 0, thoughts_tokens: int = 0, task: str | None = None,
               error: str = "") -> float:
        usd = estimate_usd(model, prompt_tokens, output_tokens, thoughts_tokens, tier, self.prices)
        now = datetime.now()
        entry = {"ts": now.isoformat(timespec="seconds"), "cmd": self.command, "pid": os.getpid(),
                 "model": model, "role": role, "task": task, "tier": tier or "standard", "status": status,
                 "in": prompt_tokens, "out": output_tokens, "think": thoughts_tokens, "usd": round(usd, 6)}
        if error:
            entry["error"] = error[:200]
        self.dir.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(entry) + "\n").encode()
        with open(self._file(now.date().isoformat()), "ab") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.write(line)
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
        return usd

    def today(self) -> DayTotals:
        """Today's totals across every process (incremental: only lines added since the last read)."""
        day = date.today().isoformat()
        with self._lock:
            if day != self._day:
                self._day, self._offset, self._totals = day, 0, DayTotals()
            f = self._file(day)
            if f.exists():
                with open(f, "rb") as fh:
                    fh.seek(self._offset)
                    chunk = fh.read()
                complete = chunk[: chunk.rfind(b"\n") + 1]  # a line still being written waits for next time
                self._offset += len(complete)
                for raw in complete.splitlines():
                    try:
                        e = json.loads(raw)
                    except ValueError:
                        continue
                    self._totals.requests += 1
                    self._totals.errors += e.get("status") != "ok"
                    self._totals.usd += float(e.get("usd") or 0.0)
            return DayTotals(self._totals.requests, self._totals.errors, self._totals.usd)

    def over_cap(self) -> str | None:
        """Why no more requests may go out today, or None."""
        if self.daily_usd <= 0:
            return None
        t = self.today()
        if t.usd >= self.daily_usd:
            return (f"daily Gemini cap reached: ~${t.usd:.2f} of ${self.daily_usd:.2f} spent today across all jobs "
                    f"({t.requests} requests); raise EDIT_ENGINE_GEMINI_DAILY_USD to continue")
        return None

    # Google's own monthly spending cap on the billing account (a 429 "exceeded its monthly spending cap"). Retrying
    # cannot help until the user raises it in AI Studio, so the first refusal is noted here and every client on this
    # machine skips its calls for SPENDING_CAP_RETRY_S; then one call tries again. On 2026-11-29 the cap held from
    # 09:35 and 4,888 requests failed one by one, each retried with backoff: every edit job slept minutes per call
    # in its mini slot, and each edits/new refresh spent ~14 min failing 84 AI reviews before it could push.
    def spending_cap(self) -> str | None:
        """Why Google's monthly spending cap blocks calls right now (noted in the last few minutes), or None."""
        try:
            d = json.loads((self.dir / SPENDING_CAP_FILE).read_text())
            at = float(d.get("at", 0))
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        if datetime.now().timestamp() - at > SPENDING_CAP_RETRY_S:
            return None
        return str(d.get("why") or "Google's monthly Gemini spending cap is reached")

    def mark_spending_cap(self, why: str) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / f".{SPENDING_CAP_FILE}.{os.getpid()}"
            tmp.write_text(json.dumps({"at": datetime.now().timestamp(), "why": why[:300]}))
            tmp.replace(self.dir / SPENDING_CAP_FILE)
        except OSError:  # the ledger must never block a render
            pass


SPENDING_CAP_FILE = "spending_cap.json"
SPENDING_CAP_RETRY_S = 600


def load_entries(directory: Path, days: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    start = date.today() - timedelta(days=days - 1)
    for i in range(days):
        f = directory / f"{(start + timedelta(days=i)).isoformat()}.jsonl"
        if not f.exists():
            continue
        for raw in f.read_text().splitlines():
            try:
                out.append(json.loads(raw))
            except ValueError:
                continue
    return out


def report(directory: Path, days: int = 7, daily_usd: float = 0.0) -> str:
    """Plain-text spend report: per day, then by model and by command over the window."""
    entries = load_entries(directory, days)
    lines = [f"Gemini spend, last {days} day(s) (estimates; the bill is in Google AI Studio / Cloud Billing)",
             f"ledger: {directory}"]
    if not entries:
        return "\n".join([*lines, "no requests recorded"])

    def agg(key) -> dict[str, list[float]]:
        acc: dict[str, list[float]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0.0])
        for e in entries:
            a = acc[key(e)]
            a[0] += 1
            a[1] += e.get("status") != "ok"
            a[2] += e.get("in", 0)
            a[3] += e.get("out", 0)
            a[4] += e.get("think", 0)
            a[5] += e.get("usd", 0.0)
        return acc

    def table(title: str, acc: dict[str, list[float]], sort_by_cost: bool) -> list[str]:
        rows = sorted(acc.items(), key=(lambda kv: -kv[1][5]) if sort_by_cost else (lambda kv: kv[0]))
        out = ["", f"{title:<34} {'reqs':>6} {'errs':>5} {'in':>8} {'out':>7} {'think':>7} {'est $':>8}"]
        for k, (n, err, i, o, t, usd) in rows:
            out.append(f"{k[:34]:<34} {int(n):>6} {int(err):>5} {i / 1e6:>7.2f}M {o / 1e6:>6.2f}M "
                       f"{t / 1e6:>6.2f}M {usd:>8.2f}")
        return out

    lines += table("day", agg(lambda e: e["ts"][:10]), sort_by_cost=False)
    lines += table("model (tier)", agg(lambda e: f"{e['model']} ({e.get('tier', 'standard')})"), sort_by_cost=True)
    lines += table("command", agg(lambda e: e.get("cmd", "?")), sort_by_cost=True)
    lines += table("role / task", agg(lambda e: e.get("task") or e.get("role", "?")), sort_by_cost=True)
    today = date.today().isoformat()
    spent = sum(e.get("usd", 0.0) for e in entries if e["ts"].startswith(today))
    cap = f"${daily_usd:.2f}/day, ~${max(0.0, daily_usd - spent):.2f} left today" if daily_usd > 0 else "none"
    lines += ["", f"today ~${spent:.2f}; daily cap (EDIT_ENGINE_GEMINI_DAILY_USD): {cap}"]
    return "\n".join(lines)


def make_ledger() -> Ledger | None:
    """The shared ledger from the environment, or None when EDIT_ENGINE_GEMINI_LEDGER_DIR=off."""
    from ..config import get_settings

    s = get_settings()
    if s.gemini_ledger_dir is None:
        return None
    return Ledger(s.gemini_ledger_dir, daily_usd=s.gemini_daily_usd, prices=parse_prices(s.gemini_prices))

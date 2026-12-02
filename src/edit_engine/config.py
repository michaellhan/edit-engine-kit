"""Project paths and environment-driven settings.

Everything configurable at runtime comes from environment variables (optionally loaded from `.env`),
so secrets never live in code or committed files.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env", override=False)


def standalone() -> bool:
    """True in a standalone copy of the engine: kit/export.py writes KIT.json at the root of the copy it shares
    (a friend's machine). There is no Mac mini, edits site, rerender queue or footage offload there: every job runs
    on that machine and nothing contacts this setup. EDIT_ENGINE_STANDALONE=1 forces it (tests)."""
    return os.environ.get("EDIT_ENGINE_STANDALONE") == "1" or (REPO_ROOT / "KIT.json").is_file()


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


def _ledger_dir() -> Path | None:
    raw = os.environ.get("EDIT_ENGINE_GEMINI_LEDGER_DIR", "")
    if raw.lower() == "off":
        return None
    if raw:
        return Path(raw)
    return Path(os.environ.get("EDIT_ENGINE_WORK_DIR", REPO_ROOT / "work")) / "gemini_ledger"


@dataclass(frozen=True)
class Settings:
    repo_root: Path = REPO_ROOT
    remotion_dir: Path = REPO_ROOT / "remotion"
    work_dir: Path = field(default_factory=lambda: Path(os.environ.get("EDIT_ENGINE_WORK_DIR", REPO_ROOT / "work")))
    output_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("EDIT_ENGINE_OUTPUT_DIR", REPO_ROOT / "output"))
    )
    assets_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("EDIT_ENGINE_ASSETS_DIR", REPO_ROOT / "assets"))
    )
    presets_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("EDIT_ENGINE_PRESETS_DIR", REPO_ROOT / "work" / "presets"))
    )
    # Remotion render concurrency. Kept at <= half the cores by default (shared machine).
    render_concurrency: int = field(default_factory=lambda: _env_int("EDIT_ENGINE_RENDER_CONCURRENCY", 4))
    # Remotion's per-frame delayRender timeout. Its 30 s default is too short on a loaded machine, and `calm`
    # pauses a heavy render (SIGSTOP) for up to 45 min while the frame fetch's wall-clock timer keeps running:
    # at 180 s every render that overlapped a test run failed (2026-11-28/29). 50 min outlasts any calm pause.
    render_timeout_ms: int = field(default_factory=lambda: _env_int("EDIT_ENGINE_RENDER_TIMEOUT_MS", 3_000_000))
    gemini_api_key: str | None = field(
        default_factory=lambda: os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or None
    )
    gemini_model: str = field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"))
    # Separate models per role; empty = fall back (director -> GEMINI_MODEL, critic -> director model).
    gemini_director_model: str = field(
        default_factory=lambda: os.environ.get("GEMINI_DIRECTOR_MODEL") or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    )
    gemini_critic_model: str = field(
        default_factory=lambda: os.environ.get("GEMINI_CRITIC_MODEL")
        or os.environ.get("GEMINI_DIRECTOR_MODEL")
        or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    )
    # Per-task model overrides, "task=model,..." (tasks: ai/gemini.py TASKS). Unset tasks use their default role.
    gemini_task_models: str = field(default_factory=lambda: os.environ.get("GEMINI_TASK_MODELS", ""))
    # Models bought at the flex tier ("gemini-4-neon,..."): half price, same model, slower; a refused or slow flex
    # call retries at the standard tier.
    gemini_flex_models: str = field(default_factory=lambda: os.environ.get("GEMINI_FLEX_MODELS", ""))
    # Hard cap on real (uncached) Gemini calls per job; past it everything falls back to heuristics.
    gemini_max_calls: int = field(default_factory=lambda: _env_int("EDIT_ENGINE_GEMINI_MAX_CALLS", 60))
    # Machine-wide daily spend cap in estimated USD, shared by every job and session (ai/ledger.py); 0 = none.
    gemini_daily_usd: float = field(default_factory=lambda: float(os.environ.get("EDIT_ENGINE_GEMINI_DAILY_USD") or 20))
    # Price overrides "model=in/out,..." in USD per 1M tokens (thinking billed as output); defaults in ai/ledger.py.
    gemini_prices: str = field(default_factory=lambda: os.environ.get("GEMINI_PRICES", ""))
    # Thinking level for director/critic calls that don't produce an edit design (ai/gemini.py FULL_THINKING);
    # "off" = every call thinks at the model's default.
    gemini_low_thinking: str = field(default_factory=lambda: os.environ.get("GEMINI_LOW_THINKING", "LOW"))
    # Where every real Gemini request is logged (one JSONL per day); "off" disables the ledger and the daily cap.
    gemini_ledger_dir: Path | None = field(default_factory=lambda: _ledger_dir())


def get_settings() -> Settings:
    return Settings()

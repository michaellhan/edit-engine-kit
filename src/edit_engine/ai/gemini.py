"""One place for every Gemini call: model per role, content-hash cache, per-job call budget, retries,
timeout, usage accounting.

Roles (each configurable, see .env.example):
  analysis  GEMINI_MODEL           routine footage tagging (Flash)
  director  GEMINI_DIRECTOR_MODEL  storyboard / creative choices (defaults to GEMINI_MODEL)
  critic    GEMINI_CRITIC_MODEL    render critique (defaults to the director model)
Some tasks inside a role run on a cheaper model by default (TASKS below; GEMINI_TASK_MODELS overrides), and
Models in GEMINI_FLEX_MODELS are bought at the flex tier (half price, same model), retrying at the standard
tier when flex fails. Flash at flex sat >90 s on a one-word prompt (2026-11-28), so list only the dear models.

Responses are cached in work/cache/gemini/<sha256>.json, keyed by model, role, prompt, response schema and
the bytes of every attached image, so re-running a job (or a second variant over the same footage) costs no
calls. The budget counts only real API calls; it is shared by everything in one job and, once spent, makes
`generate` raise BudgetExceeded, which every caller turns into its deterministic fallback. Every real request
(retries included) is also logged machine-wide by ai/ledger.py with its thinking tokens and estimated cost,
and the daily spend cap there (EDIT_ENGINE_GEMINI_DAILY_USD, shared by all jobs and sessions) raises
DailyCapReached, a BudgetExceeded, so it falls back the same way.

Nothing here ever returns timestamps to the timeline; callers validate every field against what the
deterministic code allows.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from ..config import get_settings
from .ledger import Ledger, estimate_usd, make_ledger

log = logging.getLogger(__name__)

RULED_ROLES = frozenset({"director", "critic"})  # roles whose prompts get the user's standing rules

T = TypeVar("T", bound=BaseModel)

CACHE_VERSION = 1


class GeminiUnavailable(RuntimeError):
    """No key configured, SDK error after retries, or invalid response. Callers fall back."""


class BudgetExceeded(GeminiUnavailable):
    pass


class DailyCapReached(BudgetExceeded):
    """The machine-wide daily spend cap (EDIT_ENGINE_GEMINI_DAILY_USD) is reached; callers fall back."""


class SpendingCapReached(BudgetExceeded):
    """Google's monthly spending cap on the billing account is reached (429 "exceeded its monthly spending cap").
    Never retried: calls fail fast for a few minutes (Ledger.spending_cap), then one tries again. Callers fall back."""


def _is_spending_cap(exc: Exception) -> bool:
    s = str(exc).lower()
    return "spending cap" in s and ("429" in s or "resource_exhausted" in s
                                    or getattr(exc, "code", None) == 429 or getattr(exc, "status_code", None) == 429)


class _EmptyResponse(GeminiUnavailable):
    def __init__(self, msg: str, usage: tuple[int, int, int]):
        super().__init__(msg)
        self.usage = usage


@dataclass
class Usage:
    calls: int = 0
    cache_hits: int = 0
    failures: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    thoughts_tokens: int = 0  # billed as output; not part of output_tokens
    usd: float = 0.0  # estimate (ai/ledger.py PRICES)
    by_role: dict[str, int] = field(default_factory=dict)
    by_model: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "cache_hits": self.cache_hits,
            "failures": self.failures,
            "prompt_tokens": self.prompt_tokens,
            "output_tokens": self.output_tokens,
            "thoughts_tokens": self.thoughts_tokens,
            "usd_estimate": round(self.usd, 4),
            "by_role": dict(self.by_role),
            "by_model": dict(self.by_model),
        }


# Task routing. A call's role says how it is treated (timeouts, budget accounting); its response schema says
# what the call is, and some of those tasks are cheap enough in kind to run on a cheaper model than the role's.
# Each task uses GEMINI_TASK_MODELS[task] if set (e.g. "judge=gemini-4-neon,soundbite_rating=gemini-4-hydrogen"),
# else the model of its default role. Ranked by how much the finished edit depends on them (2026-11-28):
#   design, concepts, critique (revised design), remake picks, ref insight, playbook -> stay on their role
#   judge (pairwise winner), soundbite_rating (pre-filter for the director), ref_breakdown,
#   translation, song_id (verified by chroma afterwards) -> listed below
TASKS: dict[str, tuple[tuple[str, str], str]] = {
    # task: ((role, schema class name), default role whose model it runs on)
    "soundbite_rating": (("director", "BiteRatings"), "analysis"),
    "translation": (("director", "BiteTranslations"), "analysis"),
    "song_id": (("director", "Guess"), "analysis"),
    "ref_breakdown": (("director", "Breakdown"), "analysis"),
    # judgecal 2026-11-28, 10 known-answer pairs: neon 8/10, gemini-3.8-flash 8/10 (0 wrong, 0 split),
    # gemini-4-hydrogen 7/10; all three miss off-beat cuts. Flash judges as well at a quarter of the price.
    "judge": (("critic", "PairVerdict"), "analysis"),
    "judge_noted": (("critic", "NotedVerdict"), "analysis"),
    "judge_notes": (("critic", "WatchNotes"), "analysis"),
    # Draft mode (create --drafts flash, the default since 2026-11-28): concepts and first designs on the analysis
    # model; the director model is spent only on the critique's redesign of the judge's pick. Default: director.
    "concepts": (("director", "ConceptSet"), "director"),
    "design": (("director", "DesignSet"), "director"),
}

# Thinking is billed as output (Neon: ~5x the visible answer even on a short prompt, 2026-11-28). Director and
# critic calls think at GEMINI_LOW_THINKING ("LOW") except the ones whose answer is an edit design: a fresh design
# or the critique's revised design. A model that rejects the level is retried without it.
FULL_THINKING = {"DesignSet", "RefComparison"}
_TASK_BY_CALL = {call: task for task, (call, _) in TASKS.items()}


def task_for(role: str, schema: type[BaseModel] | None) -> str | None:
    return _TASK_BY_CALL.get((role, schema.__name__)) if schema is not None else None


def parse_task_models(spec: str) -> dict[str, str]:
    """'judge=gemini-3.8-flash, song_id=gemini-3.8-flash' -> {task: model}; unknown tasks are an error."""
    out: dict[str, str] = {}
    for item in filter(None, (p.strip() for p in spec.split(","))):
        task, _, model = item.partition("=")
        task, model = task.strip(), model.strip()
        if task not in TASKS or not model:
            raise ValueError(f"GEMINI_TASK_MODELS: bad entry {item!r} (tasks: {', '.join(TASKS)})")
        out[task] = model
    return out


@dataclass
class Image:
    """An image or video attachment. Its hash is part of the cache key.

    `fps`: frames per second Gemini samples from a video. Without it Gemini samples 1 fps, which cannot
    see an edit: on palantir-dominance-16s it reported cuts on a 1-second grid and missed 5 of 15 shots,
    while at 8 fps it found all 14 cuts within 0.05 s plus the ramps and flashes (10.7k vs 2.1k tokens)."""

    data: bytes
    mime: str = "image/jpeg"
    label: str = ""  # sent as a text part right before the image (e.g. "segment s12:")
    fps: float | None = None  # videos only

    @property
    def digest(self) -> str:
        fps = f"\0fps={self.fps:g}".encode() if self.fps else b""
        return hashlib.sha256(self.label.encode() + b"\0" + self.data + fps).hexdigest()


VIDEO_FPS = 8.0  # enough to see 0.25 s shots, flash frames, ramps and beat sync in an edit
MAX_VIDEO_FRAMES = 480  # cap per video (a 60 s reference samples at 8 fps, a 2 min one at 4 fps)


def video_fps(duration_s: float) -> float:
    """The sampling rate for an edit-length video: VIDEO_FPS, lowered so long videos stay within budget."""
    if duration_s <= 0:
        return VIDEO_FPS
    return round(max(1.0, min(VIDEO_FPS, MAX_VIDEO_FRAMES / duration_s)), 2)


def video_image(path: Path, label: str) -> Image:
    """A rendered edit or reference as a Gemini video part, sampled densely enough to see the editing."""
    from ..media import probe_video

    try:
        dur = probe_video(path).duration
    except Exception:  # noqa: BLE001 - an unprobeable file still gets the default rate
        dur = 0.0
    return Image(data=path.read_bytes(), mime="video/mp4", label=label, fps=video_fps(dur))


def _part(im: Image) -> Any:
    from google.genai import types

    if im.fps and im.mime.startswith("video/"):
        return types.Part(inline_data=types.Blob(data=im.data, mime_type=im.mime),
                          video_metadata=types.VideoMetadata(fps=im.fps))
    return types.Part.from_bytes(data=im.data, mime_type=im.mime)


class GeminiClient:
    def __init__(
        self,
        api_key: str | None,
        models: dict[str, str],
        cache_dir: Path,
        max_calls: int = 60,
        timeout_ms: int = 90_000,
        retries: int = 2,
        transport: Any = None,
        flex_models: set[str] | frozenset[str] = frozenset(),
        ledger: Ledger | None = None,
        low_thinking: str | None = None,
    ):
        """`transport` replaces the SDK in tests: a callable (model, contents, config_dict) -> (text, usage),
        usage = (prompt, output) or (prompt, output, thinking) tokens. `ledger` logs every real request
        machine-wide and enforces the daily spend cap (make_client passes the shared one)."""
        self.ledger = ledger
        self.low_thinking = low_thinking  # e.g. "LOW"; None = every call thinks at the model's default
        self._no_thinking_level: set[str] = set()  # models that rejected a thinking level
        self.api_key = api_key
        self.models = models
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.timeout_ms = timeout_ms
        self.retries = retries
        self.usage = Usage()
        self.flex_models = frozenset(flex_models)
        self._transport = transport
        self._client = None
        self._lock = threading.Lock()
        self._spending_cap: tuple[float, str] | None = None  # (when, why): this client's own note, ledger or not

    @property
    def available(self) -> bool:
        return bool(self.api_key) or self._transport is not None

    def blocked(self) -> str | None:
        """Why a real call would be refused right now without trying (a spend cap), or None. Cached answers still
        work; callers with many calls to make (siterank) check this to skip their own prep work."""
        from .ledger import SPENDING_CAP_RETRY_S

        if self._spending_cap and time.time() - self._spending_cap[0] <= SPENDING_CAP_RETRY_S:
            return self._spending_cap[1]
        if self.ledger:
            return self.ledger.spending_cap() or self.ledger.over_cap()
        return None

    def model_for(self, role: str, schema: type[BaseModel] | None = None) -> str:
        """The role's model, unless the call's schema names a task routed to its own model (see TASKS)."""
        task = task_for(role, schema)
        if task:
            routed = self.models.get(task) or self.models.get(TASKS[task][1])
            if routed:
                return routed
        return self.models.get(role) or self.models["analysis"]

    # -- cache ---------------------------------------------------------------------------------------
    def _key(self, role: str, prompt: str, schema: type[BaseModel], images: list[Image], temperature: float,
             images_key: str | None = None, model: str | None = None) -> str:
        h = hashlib.sha256()
        for part in (str(CACHE_VERSION), model or self.model_for(role), role, f"{temperature:.3f}", prompt,
                     json.dumps(schema.model_json_schema(), sort_keys=True)):
            h.update(part.encode())
            h.update(b"\0")
        if images_key is not None:
            h.update(b"images:" + images_key.encode())
        for im in images:
            h.update(im.digest.encode())
        return h.hexdigest()

    def _cache_get(self, key: str) -> str | None:
        f = self.cache_dir / f"{key}.json"
        if f.exists():
            try:
                return json.loads(f.read_text())["text"]
            except (OSError, ValueError, KeyError):
                return None
        return None

    def _cache_put(self, key: str, role: str, text: str, model: str | None = None) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_dir / f"{key}.json.tmp"
        tmp.write_text(json.dumps({"role": role, "model": model or self.model_for(role), "text": text}))
        tmp.replace(self.cache_dir / f"{key}.json")

    # -- calling -------------------------------------------------------------------------------------
    def _sdk_call(self, model: str, prompt: str, images: list[Image], schema: type[BaseModel],
                  temperature: float, media_low: bool, timeout_ms: int | None = None,
                  tier: str | None = None, thinking: str | None = None) -> tuple[str, tuple[int, int, int]]:
        from google import genai
        from google.genai import types

        with self._lock:  # one shared SDK client: a second one made by a racing thread gets garbage-collected,
            if self._client is None:  # which closes the httpx client under the other ("client has been closed")
                self._client = genai.Client(api_key=self.api_key,
                                            http_options=types.HttpOptions(timeout=self.timeout_ms))
        contents: list[Any] = []
        for im in images:
            if im.label:
                contents.append(im.label)
            contents.append(_part(im))
        contents.append(prompt)
        cfg = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=temperature,
            media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW if media_low else None,
            # The SDK sends the timeout to the server as X-Server-Timeout: it is the server's deadline too, so the
            # deep-reasoning roles need far more than the analysis default or they always 504.
            http_options=types.HttpOptions(timeout=timeout_ms) if timeout_ms else None,
            # Flex: the same model at half price, served when capacity allows (slower, can be refused).
            service_tier=tier or None,
            thinking_config=types.ThinkingConfig(thinking_level=thinking) if thinking else None,
        )
        resp = self._client.models.generate_content(model=model, contents=contents, config=cfg)
        um = resp.usage_metadata
        # Thinking tokens are billed as output but are not in candidates_token_count (uncounted before 2026-11-28).
        usage = ((um.prompt_token_count or 0), (um.candidates_token_count or 0),
                 (getattr(um, "thoughts_token_count", None) or 0)) if um else (0, 0, 0)
        if not resp.text:
            raise _EmptyResponse("empty response", usage)
        return resp.text, usage

    def generate(
        self,
        role: str,
        prompt: str,
        schema: type[T],
        images: list[Image] | Callable[[], list[Image]] | None = None,
        temperature: float = 0.3,
        media_low: bool = True,
        images_key: str | None = None,
        rules: bool | None = None,
    ) -> T:
        """Structured generation. Returns a validated `schema` instance or raises GeminiUnavailable.

        `images` may be a callable together with `images_key`, a string that identifies the images' content
        (e.g. source file identity + timestamps): the cache key then uses it and the images are only
        produced on a cache miss, so cached runs skip decoding entirely. `rules` (default: director and critic
        roles) appends the user's standing rules (userrules.py); False for calls that only describe or translate."""
        if not self.available:
            raise GeminiUnavailable("no GEMINI_API_KEY configured")
        if role in RULED_ROLES if rules is None else rules:  # creative calls carry the user's standing rules
            from ..userrules import with_rules

            prompt = with_rules(prompt)
        model = self.model_for(role, schema)
        if callable(images):
            if images_key is None:
                raise ValueError("lazy images need an images_key")
            key_images: list[Image] = []
        else:
            images = images or []
            key_images = images
        key = self._key(role, prompt, schema, key_images, temperature, images_key, model=model)
        keys = [key]
        role_model = self.model_for(role)
        if role_model != model:  # a task moved off its role's model: an answer the role's model already gave is free
            keys.append(self._key(role, prompt, schema, key_images, temperature, images_key, model=role_model))
        for k in keys:
            cached = self._cache_get(k)
            if cached is not None:
                with self._lock:
                    self.usage.cache_hits += 1
                return schema.model_validate_json(cached)
        with self._lock:
            if self.usage.calls >= self.max_calls:
                raise BudgetExceeded(f"Gemini call budget of {self.max_calls} per job is spent")
            if self.ledger and (why := self.ledger.over_cap()):
                log.warning("%s", why)
                raise DailyCapReached(why)
            if (why := self.blocked()) is not None:  # Google's monthly cap, refused in the last few minutes
                raise SpendingCapReached(why)
            self.usage.calls += 1
            self.usage.by_role[role] = self.usage.by_role.get(role, 0) + 1
        if callable(images):
            images = images()
        wanted = model
        last: Exception | None = None
        models = [model] * (self.retries + 1)
        fallback = self.models["analysis"]
        standard_only = False
        attempt = -1
        while attempt + 1 < len(models):
            attempt += 1
            model = models[attempt]
            tier = "flex" if model in self.flex_models and not standard_only else None
            thinking = self.thinking_for(role, schema, model)
            if attempt and self.ledger and (why := self.ledger.over_cap()):  # every retry is billed too
                log.warning("%s", why)
                last = DailyCapReached(why)
                break
            try:
                try:
                    if self._transport is not None:
                        text, usage = self._transport(model, prompt, images, schema, temperature)
                    else:
                        slow = role in SLOW_ROLES
                        rescue = slow and model == self.models["analysis"] and model != wanted
                        text, usage = self._sdk_call(model, prompt, images, schema, temperature, media_low,
                                                     (RESCUE_TIMEOUT_MS if rescue else SLOW_TIMEOUT_MS) if slow
                                                     else None, tier=tier, thinking=thinking)
                except Exception as exc:
                    # An empty answer still used (and billed) its tokens; anything else is logged at zero.
                    self._account(model, role, schema, tier, getattr(exc, "usage", (0, 0, 0)), error=exc)
                    raise
                # Billed whether or not the answer validates, so count it before parsing.
                self._account(model, role, schema, tier, usage)
                obj = schema.model_validate_json(text)
                self._cache_put(key, role, text, model=wanted)
                return obj
            except Exception as exc:  # network, quota, 5xx, schema mismatch
                last = exc
                if _is_spending_cap(exc):  # no tier, model or backoff retry gets past the billing account's cap
                    why = ("Google's monthly Gemini spending cap is reached (raise it at https://ai.studio/billing); "
                           f"calls skip for a few minutes, then one tries again: {str(exc)[:160]}")
                    with self._lock:
                        self._spending_cap = (time.time(), why)
                    if self.ledger:
                        self.ledger.mark_spending_cap(why)
                    log.warning("%s", why)
                    last = SpendingCapReached(why)
                    break
                if thinking and "thinking" in str(exc).lower() and "INVALID_ARGUMENT" in str(exc):
                    log.warning("%s rejects thinking level %s; retrying at its default", model, thinking)
                    self._no_thinking_level.add(model)
                    models = [*models[: attempt + 1], model, *models[attempt + 1:]]
                    continue
                deadline = "DEADLINE" in str(exc) or "504" in str(exc) or "timeout" in type(exc).__name__.lower()
                if tier and (deadline or _retryable(exc) or "service_tier" in str(exc).lower()):
                    # Flex was refused, slow or unsupported: the same model at the standard tier, before any
                    # fallback to a weaker model or to heuristics. Quality never pays for the discount.
                    log.warning("%s: %s on the %s tier failed (%s); retrying at the standard tier",
                                role, model, tier, type(exc).__name__)
                    standard_only = True
                    models = [*models[: attempt + 1], model, *models[attempt + 1:]]
                    continue
                if deadline and model != fallback and fallback not in models:
                    # The deep-reasoning models hit the server deadline (or our read timeout) on big prompts;
                    # retrying the same model rarely helps and cost 3 x 6 min (NFL design 3: 18 min). One try on
                    # the faster analysis model beats falling back to heuristics.
                    log.warning("%s: %s hit its deadline; trying %s", role, model, fallback)
                    models = [*models[: attempt + 1], fallback]
                    continue
                if attempt < len(models) - 1 and _retryable(exc):
                    time.sleep(min(20.0, 2.0 * 2**attempt) + random.uniform(0, 0.5))
                    continue
                break
        with self._lock:
            self.usage.failures += 1
        if isinstance(last, (DailyCapReached, SpendingCapReached)):
            raise last
        raise GeminiUnavailable(f"{role} call to {model} failed: {type(last).__name__}: {str(last)[:300]}")

    def thinking_for(self, role: str, schema: type[BaseModel], model: str) -> str | None:
        if (not self.low_thinking or role not in SLOW_ROLES or schema.__name__ in FULL_THINKING
                or model in self._no_thinking_level):
            return None
        return self.low_thinking

    def _account(self, model: str, role: str, schema: type[BaseModel], tier: str | None,
                 usage: tuple[int, ...], error: Exception | None = None) -> None:
        pt, ot, th = (tuple(usage) + (0, 0, 0))[:3]
        usd = estimate_usd(model, pt, ot, th, tier, self.ledger.prices if self.ledger else None)
        if self.ledger is not None:
            try:
                self.ledger.record(model=model, role=role, tier=tier, task=task_for(role, schema),
                                   status="error" if error else "ok", prompt_tokens=pt, output_tokens=ot,
                                   thoughts_tokens=th,
                                   error=f"{type(error).__name__}: {error}" if error else "")
            except OSError as exc:  # the ledger must never block a render
                log.warning("gemini ledger write failed: %s", exc)
        with self._lock:
            self.usage.prompt_tokens += pt
            self.usage.output_tokens += ot
            self.usage.thoughts_tokens += th
            self.usage.usd += usd
            if not error:
                self.usage.by_model[model] = self.usage.by_model.get(model, 0) + 1


def _retryable(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code == 429 or code >= 500
    name = type(exc).__name__.lower()
    return any(k in name for k in ("timeout", "connection", "servererror"))


SLOW_ROLES = {"director", "critic"}
SLOW_TIMEOUT_MS = 360_000  # also the server-side deadline (X-Server-Timeout)
RESCUE_TIMEOUT_MS = 180_000  # the analysis model standing in for a timed-out director / critic (90 s was too short)


def make_client(transport: Any = None, max_calls: int | None = None) -> GeminiClient:
    """Client for one job, configured from the environment."""
    s = get_settings()
    return GeminiClient(
        api_key=s.gemini_api_key,
        models={"analysis": s.gemini_model, "director": s.gemini_director_model, "critic": s.gemini_critic_model,
                **parse_task_models(s.gemini_task_models)},
        cache_dir=s.work_dir / "cache" / "gemini",
        max_calls=s.gemini_max_calls if max_calls is None else max_calls,
        transport=transport,
        flex_models={m.strip() for m in s.gemini_flex_models.split(",") if m.strip()},
        ledger=make_ledger() if s.gemini_api_key or transport is not None else None,
        low_thinking=(s.gemini_low_thinking.upper() if s.gemini_low_thinking.lower() not in ("", "off") else None),
    )

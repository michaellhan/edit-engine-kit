"""The niche database contract (`niches/data/niches.json`).

Evidence levels are explicit everywhere a claim is made, so the engine (and a reader) can tell a fetched
number from an inference:

- verified        fetched by `niches.probe` from TikTok's public pages (carries fetched_at)
- measured        computed by our own code from a downloaded sample video (reference.analyze_reference)
- model_observed  Gemini watched the sample video at 8 fps and described it (craft only; can be wrong)
- observed        read by a researcher on a cited page (article, licence page, caption)
- hypothesis      inference: plausible, untested
- judged          a score assigned by rubric from the evidence above (rationale given)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["corporate_intellectual", "sports", "ironic"]
Evidence = Literal["verified", "measured", "model_observed", "observed", "hypothesis", "judged"]
Permission = Literal["permitted", "restricted", "unclear"]


class AccountSummary(BaseModel):
    """An account's latest videos (all topics), from `probe.recent` (evidence: verified)."""
    n: int = 0
    median_views: int | None = None
    p25_views: int | None = None
    p75_views: int | None = None
    max_views: int | None = None
    median_views_per_follower: float | None = None
    share_over_100k: float | None = None
    share_over_1m: float | None = None
    share_over_followers: float | None = None
    posts_per_week: float | None = None
    window: list[str | None] | None = None


class Account(BaseModel):
    handle: str
    url: str
    role: Literal["small_outperformer", "small", "established", "official", "one_hit"] = "small"
    niche_share: str = ""  # how much of the account is this niche (researcher's note)
    followers: int | None = None
    verified_badge: bool = False
    recent: AccountSummary = Field(default_factory=AccountSummary)
    fetched_at: str | None = None
    error: str | None = None


class Sound(BaseModel):
    title: str | None = None
    author: str | None = None
    original: bool | None = None
    id: str | None = None


class VideoEvidence(BaseModel):
    """One TikTok video as fetched (evidence: verified)."""
    url: str
    handle: str
    posted: str | None = None
    duration_s: int | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    author_followers: int | None = None
    views_per_follower: float | None = None
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    sound: Sound = Field(default_factory=Sound)
    fetched_at: str


class Claim(BaseModel):
    aspect: str  # hook | pacing | music | transitions | grade | text | structure | footage | ...
    claim: str
    evidence: Evidence
    source: str = ""


class FootageSource(BaseModel):
    name: str
    url: str = ""
    permission: Permission = "unclear"
    licence: str = ""
    notes: str = ""


class MeasuredCraft(BaseModel):
    """Medians over the downloaded sample videos (evidence: measured)."""
    n_videos: int = 0
    videos: list[str] = Field(default_factory=list)
    duration_s: float | None = None
    cuts_per_second: float | None = None
    median_shot_s: float | None = None
    first_cut_s: float | None = None
    tempo_bpm: float | None = None
    beats_per_cut: float | None = None
    on_beat: float | None = None
    flash_rate: float | None = None
    shake_rate: float | None = None
    slowmo_share: float | None = None
    luma: float | None = None
    saturation: float | None = None
    tint: str | None = None
    letterbox: float | None = None
    text_share: float | None = None
    text_band: str | None = None
    per_video: list[dict] = Field(default_factory=list)


class Score(BaseModel):
    value: float  # 0-10, higher is better for us (for competition: 10 = least crowded)
    basis: Evidence
    rationale: str


class Scores(BaseModel):
    viral_potential: Score
    low_competition: Score
    repeatability: Score
    footage_availability: Score
    automation_fit: Score
    overall: float


class NicheMetrics(BaseModel):
    """Niche-level numbers computed from the verified evidence (evidence: verified)."""
    videos: int = 0
    recent_videos: int = 0  # posted in the last 12 months; reach numbers below use these when >= 2
    small_account_videos: int = 0
    median_views: int | None = None
    median_views_per_follower_small: float | None = None
    max_views_per_follower_small: float | None = None
    small_accounts: int = 0
    repeatable_small_accounts: int = 0
    established_accounts: int = 0
    newest_video: str | None = None


class EngineHints(BaseModel):
    """How the engine should produce this niche (hypothesis until rendered and judged)."""
    style: str  # a styles/*.json id
    alt_styles: list[str] = Field(default_factory=list)
    account: str = ""  # account cluster id
    hashtags: list[str] = Field(default_factory=list)
    footage_queries: list[str] = Field(default_factory=list)
    brief: str = ""  # passed to `create --brief`


class Niche(BaseModel):
    id: str
    name: str
    category: Category
    subjects: list[str]
    summary: str
    status: Literal["verified", "partial", "hypothesis"]
    evidence_strength: Literal["strong", "moderate", "weak"]
    rank_in_category: int = 0
    rank_overall: int = 0
    metrics: NicheMetrics
    scores: Scores
    accounts: list[Account] = Field(default_factory=list)
    videos: list[VideoEvidence] = Field(default_factory=list)
    sounds: list[dict] = Field(default_factory=list)
    craft: list[Claim] = Field(default_factory=list)
    measured_craft: MeasuredCraft | None = None
    footage_sources: list[FootageSource] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    competition: str = ""
    risks: list[str] = Field(default_factory=list)
    concept_seeds: list[str] = Field(default_factory=list)
    engine: EngineHints
    research_notes: str = ""
    queries_used: list[str] = Field(default_factory=list)


class AccountCluster(BaseModel):
    """A proposed TikTok account and the niches it rotates through (hypothesis)."""
    id: str
    name: str
    category: Category
    niches: list[str]
    rationale: str


class NicheDB(BaseModel):
    schema_version: int = 1
    generated_at: str
    method: dict
    accounts: list[AccountCluster] = Field(default_factory=list)
    niches: list[Niche]

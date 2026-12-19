"""Pydantic schemas for internal evidence/metrics and the published output.csv contract.

Separates internal deterministic statuses (`measured`, `provisional`, `missing`, `undefined`)
from the official `dataset/output_json.md` serialized statuses (`confirmed`, `pending`,
`partial_window`, `unavailable`, `projected`).
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Status Enums
# ---------------------------------------------------------------------------


class InternalMetricStatus(str, Enum):
    """Hard Rule 4.7 internal status taxonomy."""

    MEASURED = "measured"
    PROVISIONAL = "provisional"
    MISSING = "missing"
    UNDEFINED = "undefined"


class OutputMetricStatus(str, Enum):
    """Official `dataset/output_json.md` serialized status taxonomy."""

    CONFIRMED = "confirmed"
    PENDING = "pending"
    PARTIAL_WINDOW = "partial_window"
    UNAVAILABLE = "unavailable"
    PROJECTED = "projected"


OUTPUT_COLUMNS: tuple[str, ...] = (
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
)


# ---------------------------------------------------------------------------
# Internal Domain Models (read from cleaned.sqlite with cutoff applied)
# ---------------------------------------------------------------------------


class CampaignBrief(BaseModel):
    campaign_id: str
    brief_file: str
    title: str
    about: str
    primary_metric_text: str
    qualifying_outcome_text: str
    total_budget_usd: Optional[float] = None
    testing_allowance_usd: Optional[float] = None
    decision_deadline_text: str
    raw_markdown: str


class RequestRecord(BaseModel):
    case_id: str
    campaign_id: str
    split: Literal["scored", "sample"]
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
    success_event: str
    outcome_value_usd: Optional[float] = None
    incentive_cost_usd: Optional[float] = None
    secondary_metric: str
    secondary_operator: Literal["<=", ">="]
    secondary_limit_pct: float
    is_indivisible_block: bool = False
    is_full_budget_alternative: bool = False
    requires_positive_net_value: bool = False
    active_shared_caps: list[dict[str, Any]] = Field(default_factory=list)
    active_question_contributions: dict[str, float] = Field(default_factory=dict)
    question_test_media_per_arm_usd: Optional[float] = None
    question_test_setup_fee_usd: Optional[float] = None
    question_test_deadline: Optional[str] = None
    uncertainty_audit: Optional[dict[str, Any]] = None
    asks_forecast: bool = False
    asks_creative_brief: bool = False
    asks_followup_test: bool = False
    asks_language_check: bool = False
    asks_peer_benchmark: bool = False
    asks_video_window: bool = False


class ScopeRecord(BaseModel):
    scope_id: str
    case_id: Optional[str] = None
    scope_type: Literal["client", "peer"]
    country: str
    region: Optional[str] = None
    audience: str
    platform: str
    channel: str
    device: Optional[str] = None
    os: Optional[str] = None
    audience_language_raw: Optional[str] = None
    audience_language_norm: Optional[str] = None
    age_band: Optional[str] = None
    age_band_norm: Optional[str] = None
    eligible: Optional[bool] = None
    max_spend_usd: Optional[float] = None


class AdRecord(BaseModel):
    ad_id: str
    campaign_id: str
    ad_copy: Optional[str] = None
    ad_copy_language: str
    cta_raw: Optional[str] = None
    cta_norm: Optional[str] = None
    media_paths: list[str] = Field(default_factory=list)
    media_type: Literal["text_only", "single_image", "carousel_images", "video"]
    all_media_exist_on_disk: bool
    ad_source: Literal["campaign", "peer"]
    brand: str


class DeliveryRecord(BaseModel):
    delivery_id: str
    scope_id: str
    ad_id: str
    case_id: Optional[str] = None
    campaign_id: str
    ad_source: Literal["campaign", "peer"]
    delivery_date: str
    impressions: int
    clicks: int
    interactions: Optional[int] = None
    video_starts: Optional[int] = None
    spend_usd: float
    is_multi_delivery_scope_ad: bool = False


class OutcomeSnapshot(BaseModel):
    report_id: str
    delivery_id: str
    event: str
    stage: Literal["funnel", "outcome"]
    count: Optional[int] = None
    reported_on: str
    settles_on: Optional[str] = None
    measurement_definition: Optional[str] = None
    definition_category: str = "standard"
    is_non_comparable_extract: bool = False
    snapshot_seq: int = 1
    snapshot_count_for_key: int = 1


class SecondarySnapshot(BaseModel):
    report_id: str
    delivery_id: str
    metric: str
    numerator: Optional[int] = None
    denominator: Optional[int] = None
    window_days: int
    reported_on: str
    settles_on: Optional[str] = None
    delivery_date: str
    days_since_delivery: int
    supersedes_prior_numeric_with_pending: bool = False
    snapshot_seq: int = 1
    snapshot_count_for_key: int = 1


class AdLimitSnapshot(BaseModel):
    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: Optional[float] = None
    remaining_capacity: Optional[int] = None
    effective_on: str
    reported_on: str
    reason: str
    limit_type: str
    is_indivisible_block: bool = False
    indivisible_block_price_usd: Optional[float] = None
    parsed_contribution_usd: Optional[float] = None
    is_next_cycle_revision: bool = False
    is_superseded_draft: bool = False
    has_creative_clearance_rule: bool = False
    parsed_test_slots: list[dict[str, Any]] = Field(default_factory=list)
    parse_status: str = "note_only"


class VideoSegmentRecord(BaseModel):
    segment_report_id: str
    delivery_id: str
    segment_start_ms: int
    segment_end_ms: int
    duration_ms: int
    segment_start_s: float
    segment_end_s: float
    delivery_window_start_ms: int
    delivery_window_end_ms: int
    delivery_starts_at_zero: bool
    playbacks_at_start: int
    playbacks_at_end: int
    cta_clicks: Optional[int] = None
    reported_on: str


class ABTestArmRow(BaseModel):
    comparison_id: str
    arm_id: str
    delivery_id: str
    scope_id: str
    ad_id: str
    assignment_method: str
    changed_element: str
    held_fixed: str
    reported_on: str


class ABTestRecord(BaseModel):
    comparison_id: str
    case_id: Optional[str] = None
    arm_01_ad_id: str
    arm_02_ad_id: str
    arm_01_deliveries: list[str]
    arm_02_deliveries: list[str]
    same_scope: bool
    all_deliveries_eligible: bool
    is_multi_delivery: bool
    poolability: Literal["poolable", "non_poolable", "na_single_delivery"]
    poolability_reason: str
    diff_copy: bool
    diff_cta: bool
    diff_media: bool
    diff_video_window: bool
    diff_copy_language: bool
    multi_change_in_text: bool
    is_isolating: bool
    isolation_reason: str
    reported_on: str
    arm_rows: list[ABTestArmRow] = Field(default_factory=list)


class PeerBenchmarkRecord(BaseModel):
    delivery_id: str
    campaign_id: str
    ad_id: str
    brand: str
    scope_id: str
    country: str
    region: Optional[str] = None
    audience: str
    platform: str
    channel: str
    audience_language: Optional[str] = None
    ad_copy_language: str
    delivery_date: str
    spend_usd: float
    outcome_event: Optional[str] = None
    outcome_count: Optional[int] = None
    outcome_reported_on: Optional[str] = None
    outcome_measurement_definition: Optional[str] = None
    secondary_metric: Optional[str] = None
    secondary_rate_pct: Optional[float] = None
    secondary_window_days: Optional[int] = None


class CaseBundle(BaseModel):
    """Complete cutoff-enforced evidence bundle for a single case_id."""

    request: RequestRecord
    brief: CampaignBrief
    scopes: dict[str, ScopeRecord]
    ads: dict[str, AdRecord]
    deliveries: dict[str, DeliveryRecord]
    # Latest in-cutoff snapshots per delivery_id (never summed, never post-as_of)
    latest_outcomes: dict[str, OutcomeSnapshot] = Field(default_factory=dict)
    latest_funnels: dict[str, list[OutcomeSnapshot]] = Field(default_factory=dict)
    latest_secondaries: dict[str, SecondarySnapshot] = Field(default_factory=dict)
    # Active (reported_on <= as_of AND effective_on <= as_of) vs future-release (reported_on <= as_of < effective_on)
    active_ad_limits: dict[tuple[str, str], AdLimitSnapshot] = Field(default_factory=dict)
    future_ad_limits: dict[tuple[str, str], list[AdLimitSnapshot]] = Field(default_factory=dict)
    ab_tests: list[ABTestRecord] = Field(default_factory=list)
    video_segments: dict[str, list[VideoSegmentRecord]] = Field(default_factory=dict)
    peer_benchmarks: list[PeerBenchmarkRecord] = Field(default_factory=list)
    cutoff_excluded_counts: dict[str, int] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Internal Computed Metric Models
# ---------------------------------------------------------------------------


class ComputedMetric(BaseModel):
    name: str
    value: Optional[float] = None
    unit: str
    internal_status: InternalMetricStatus
    output_status: OutputMetricStatus
    reason: str = ""
    source_id: Optional[str] = None
    settles_on: Optional[str] = None
    numerator: Optional[int] = None
    denominator: Optional[int] = None
    spend_usd: Optional[float] = None
    qualifying_outcomes: Optional[int] = None
    window_days: Optional[int] = None
    days_since_delivery: Optional[int] = None


class SecondaryEvaluation(BaseModel):
    metric: ComputedMetric
    operator: Literal["<=", ">="]
    limit_pct: float
    meets_limit: Optional[bool] = None
    establishes_compliance: bool = False
    best_case_pct: Optional[float] = None
    worst_case_pct: Optional[float] = None
    max_tolerable_additional: Optional[int] = None
    compliance_basis: str = "standard"


class PlacementMetrics(BaseModel):
    delivery_id: str
    ad_id: str
    scope_id: str
    spend_usd: float
    impressions: int
    clicks: int
    ctr: ComputedMetric
    primary: ComputedMetric
    secondary: SecondaryEvaluation
    qualifying_outcomes: Optional[int] = None
    projected_outcomes: Optional[int] = None
    projected_net_value_usd: Optional[float] = None
    net_value_per_dollar: Optional[float] = None
    unit_contribution_usd: Optional[float] = None
    reservation_price_usd: Optional[float] = None


# ---------------------------------------------------------------------------
# Published `output.csv` JSON Cell Contracts (dataset/output_json.md)
# ---------------------------------------------------------------------------


class ScopeRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope_id: str


class AllocationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ad_variant_id: str
    scope: ScopeRef
    allocation_usd: float = Field(ge=0)


class PrimaryMetricOutput(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str
    value: Optional[float | int] = None
    unit: str
    status: OutputMetricStatus


class SecondaryMetricOutput(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str
    value: Optional[float] = None
    unit: str = "percent"
    status: OutputMetricStatus
    operator: Literal["<=", ">="]
    limit: float
    meets_limit: Optional[bool] = None
    numerator: Optional[int] = None
    denominator: Optional[int] = None
    best_case_value: Optional[float] = None
    worst_case_value: Optional[float] = None


class DecisionMetricItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    ad_variant_id: str
    scope: ScopeRef
    spend_usd: Optional[float] = None
    qualifying_outcomes: Optional[int] = None
    primary: PrimaryMetricOutput
    secondary: SecondaryMetricOutput


class CreativeRecommendationItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    ad_variant_id: Optional[str] = None
    element: str
    proposed_change: str
    reference: Optional[str] = None
    reason: Optional[str] = None
    source_id: Optional[str] = None


class ComparisonItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    status: Literal["analyzed", "proposed"]
    comparison_id: Optional[str] = None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]
    finding: Optional[str] = None
    decision_rule: Optional[str] = None
    estimated_cost_usd: Optional[float] = None
    available_for_test_usd: Optional[float] = None
    fits_budget: Optional[bool] = None
    fits_deadline: Optional[bool] = None
    sample_size_per_arm: Optional[int] = None
    result_date: Optional[str] = None

    @field_validator("comparison_id")
    @classmethod
    def _check_comp_id(cls, v: Optional[str], info: Any) -> Optional[str]:
        status = info.data.get("status")
        if status == "proposed" and v is not None:
            raise ValueError("proposed comparison must have comparison_id=null")
        if status == "analyzed" and not v:
            raise ValueError("analyzed comparison must include comparison_id")
        return v


class EvidenceRefItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    detail: str


class OutputRow(BaseModel):
    """Schema-validated representation of one row in `output.csv`."""

    case_id: str
    allocations: list[AllocationItem] = Field(default_factory=list)
    unallocated_budget_usd: Optional[float] = None
    decision_metrics: list[DecisionMetricItem] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendationItem] = Field(default_factory=list)
    comparisons: list[ComparisonItem] = Field(default_factory=list)
    evidence_refs: list[EvidenceRefItem] = Field(default_factory=list)
    rationale: str

    @field_validator("unallocated_budget_usd")
    @classmethod
    def _non_negative_unalloc(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and v < -1e-6:
            raise ValueError(f"unallocated_budget_usd cannot be negative: {v}")
        return round(v, 2) if v is not None else None

    @field_validator("rationale")
    @classmethod
    def _non_empty_rationale(cls, v: str) -> str:
        s = (v or "").strip()
        if not s:
            raise ValueError("rationale must be non-empty")
        return " ".join(s.splitlines())

    def to_csv_dict(self) -> dict[str, Any]:
        """Serialize into compact single-line JSON cells matching SUBMISSION.md."""

        def dump_list(items: list[BaseModel]) -> str:
            payload = [i.model_dump(mode="json", exclude_none=False) for i in items]
            # Strip purely optional None keys on items where output_json.md omits unused fields,
            # while ALWAYS preserving required nullable fields (`value`, `meets_limit`, `comparison_id`, `ad_variant_id`).
            cleaned = [_strip_optional_nones(obj) for obj in payload]
            return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))

        unalloc_str: Any = "null" if self.unallocated_budget_usd is None else _format_num(self.unallocated_budget_usd)
        return {
            "case_id": self.case_id,
            "allocations_json": dump_list(self.allocations),
            "unallocated_budget_usd": unalloc_str,
            "decision_metrics_json": dump_list(self.decision_metrics),
            "creative_recommendations_json": dump_list(self.creative_recommendations),
            "comparisons_json": dump_list(self.comparisons),
            "evidence_refs_json": dump_list(self.evidence_refs),
            "rationale": self.rationale,
        }


_KEEP_NULL_KEYS = frozenset({"value", "meets_limit", "comparison_id", "ad_variant_id"})


def _strip_optional_nones(obj: Any) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if v is None and k not in _KEEP_NULL_KEYS:
                continue
            out[k] = _strip_optional_nones(v)
        return out
    if isinstance(obj, list):
        return [_strip_optional_nones(x) for x in obj]
    return obj


def _format_num(val: float) -> float | int:
    r = round(float(val), 2)
    return int(r) if r.is_integer() else r


def make_fallback_row(
    case_id: str,
    known_budget_usd: Optional[float],
    failure_category: str,
    detail: str,
    needed_for_plan: str,
    verified_evidence_refs: Optional[list[EvidenceRefItem]] = None,
) -> OutputRow:
    """Build a Section 9 conservative schema-valid fallback row.

    Never fabricates allocations, metrics, creatives, or an unknown budget.
    """
    budget_note = (
        f"Full budget (${_format_num(known_budget_usd)}) left unallocated."
        if known_budget_usd is not None
        else "Budget could not be reliably parsed and is reported as null rather than guessed."
    )
    rationale = (
        f"Fallback plan (failure_category={failure_category}): {detail} "
        f"{budget_note} Required for a valid plan: {needed_for_plan}"
    )
    return OutputRow(
        case_id=case_id,
        allocations=[],
        unallocated_budget_usd=known_budget_usd,
        decision_metrics=[],
        creative_recommendations=[],
        comparisons=[],
        evidence_refs=verified_evidence_refs or [],
        rationale=rationale,
    )

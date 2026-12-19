"""Deterministic placement candidate construction and hard eligibility gating.

Implements Steps 1-2 of Section 8.2:
  1. Exclude ineligible placements (scope eligibility, scope zero cap, non-campaign ad,
     active ad_limits zero cap / zero remaining_capacity, optional creative clearance gates,
     non-poolable confounded multi-delivery arms).
  2. Exclude placements whose secondary-limit compliance cannot be established
     (breach, missing, undefined, or provisional without mathematical worst-case proof).

Zero LLM calls. All headroom and compliance calculations are plain Python.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from agent.metrics import evaluate_placement_metrics, pool_arm_metrics
from agent.schemas import (
    ABTestRecord,
    AdLimitSnapshot,
    CaseBundle,
    InternalMetricStatus,
    PlacementMetrics,
)


@dataclass
class EvaluatedCandidate:
    """One `(scope_id, ad_id)` placement evaluated for eligibility, compliance, and headroom."""

    scope_id: str
    ad_id: str
    delivery_ids: list[str]
    metrics: PlacementMetrics
    is_eligible: bool
    exclusion_reasons: list[str] = field(default_factory=list)
    scope_cap_usd: float = 0.0
    ad_cap_usd: Optional[float] = None
    capacity_cap_usd: Optional[float] = None
    effective_headroom_usd: float = 0.0
    active_limit: Optional[AdLimitSnapshot] = None
    pooled_from_ab: Optional[str] = None


def _find_ab_for_deliveries(bundle: CaseBundle, delivery_ids: list[str]) -> Optional[ABTestRecord]:
    dset = set(delivery_ids)
    for ab in bundle.ab_tests:
        if dset.issubset(set(ab.arm_01_deliveries)) or dset.issubset(set(ab.arm_02_deliveries)):
            return ab
    return None


def evaluate_candidates(
    bundle: CaseBundle,
    creative_eligibility: Optional[dict[tuple[str, str], tuple[bool, str]]] = None,
) -> list[EvaluatedCandidate]:
    """Build and evaluate every client `(scope_id, ad_id)` placement in a CaseBundle.

    Parameters
    ----------
    bundle:
        Cutoff-enforced `CaseBundle` from `DataStore.get_case_bundle()`.
    creative_eligibility:
        Optional Phase 3 override mapping `(scope_id, ad_id) -> (is_cleared, reason)`
        for multimodal artwork/video/CTA clearance checks.
    """
    req = bundle.request
    by_scope_ad: dict[tuple[str, str], list[str]] = defaultdict(list)
    for did in sorted(bundle.deliveries.keys()):
        d = bundle.deliveries[did]
        by_scope_ad[(d.scope_id, d.ad_id)].append(did)

    results: list[EvaluatedCandidate] = []
    for (scope_id, ad_id), dids in sorted(by_scope_ad.items()):
        scope = bundle.scopes[scope_id]
        ad = bundle.ads[ad_id]
        active_lim = bundle.active_ad_limits.get((scope_id, ad_id))
        reasons: list[str] = []
        pooled_ab_id: Optional[str] = None

        # Multi-delivery (scope_id, ad_id) handling (User Decision #5)
        if len(dids) > 1:
            ab = _find_ab_for_deliveries(bundle, dids)
            if ab is not None and ab.poolability == "poolable":
                pm = pool_arm_metrics(bundle, dids)
                pooled_ab_id = ab.comparison_id
            else:
                # Never blindly combine non-poolable deliveries; evaluate first delivery for
                # reporting context and exclude placement from funding due to confounded pooling.
                pm = evaluate_placement_metrics(bundle, dids[0])
                ab_reason = ab.poolability_reason if ab else "multiple deliveries without verified disjoint pooling"
                reasons.append(f"non_poolable_multi_delivery ({ab_reason})")
        else:
            pm = evaluate_placement_metrics(bundle, dids[0])

        # --- Gate 1: Scope & ad eligibility ---
        if ad.ad_source != "campaign":
            reasons.append("peer_ad_not_fundable")
        if scope.eligible is not True:
            reasons.append("scope_ineligible")
        if scope.max_spend_usd is not None and scope.max_spend_usd <= 0.0:
            reasons.append("scope_cap_zero")

        # --- Gate 2: Active ad_limits ---
        if active_lim is not None:
            if active_lim.max_spend_usd is not None and active_lim.max_spend_usd <= 0.0:
                reasons.append(f"ad_limit_zero_spend ({active_lim.limit_id})")
            if active_lim.remaining_capacity is not None and active_lim.remaining_capacity <= 0:
                reasons.append(f"ad_limit_zero_capacity ({active_lim.limit_id})")

        # --- Gate 3: Optional Phase 3 creative clearance override ---
        if creative_eligibility is not None and (scope_id, ad_id) in creative_eligibility:
            is_cleared, clear_reason = creative_eligibility[(scope_id, ad_id)]
            if not is_cleared:
                reasons.append(f"creative_clearance_failed ({clear_reason})")

        # --- Gate 4: Primary metric validity ---
        if pm.primary.internal_status != InternalMetricStatus.MEASURED or pm.primary.value is None:
            reasons.append(
                f"primary_not_measured ({pm.primary.internal_status.value}/{pm.primary.output_status.value})"
            )

        # --- Gate 5: Secondary metric compliance (Hard Rule 4.7) ---
        if not pm.secondary.establishes_compliance:
            if pm.secondary.meets_limit is False:
                reasons.append(
                    f"secondary_limit_breached ({pm.secondary.metric.value}% fails "
                    f"{pm.secondary.operator} {pm.secondary.limit_pct}%)"
                )
            else:
                reasons.append(
                    f"secondary_compliance_unestablished ({pm.secondary.metric.internal_status.value}/"
                    f"{pm.secondary.metric.output_status.value})"
                )

        # --- Gate 6: Net value profitability (never fund <= 0 net value) ---
        if req.objective == "net_value" and pm.primary.value is not None and pm.primary.value <= 0.0:
            reasons.append(f"non_positive_net_value ({pm.primary.value})")

        # --- Headroom calculation (User Decisions #3 & #4) ---
        # NULL scope.max_spend_usd on eligible scope -> no extra scope-level cap below request budget
        if scope.eligible is True:
            scope_cap = (
                req.budget_usd
                if scope.max_spend_usd is None
                else min(req.budget_usd, float(scope.max_spend_usd))
            )
        else:
            scope_cap = 0.0

        ad_cap: Optional[float] = None
        cap_spend: Optional[float] = None
        headroom = max(0.0, scope_cap)

        if active_lim is not None:
            if active_lim.max_spend_usd is not None:
                ad_cap = float(active_lim.max_spend_usd)
                headroom = min(headroom, ad_cap)
            if active_lim.remaining_capacity is not None:
                if active_lim.remaining_capacity <= 0:
                    cap_spend = 0.0
                    headroom = 0.0
                elif pm.qualifying_outcomes is not None and pm.qualifying_outcomes > 0 and pm.spend_usd > 0:
                    # Decision #4: compute capacity spending cap only when capacity & CPO are valid
                    cpo = pm.spend_usd / pm.qualifying_outcomes
                    cap_spend = round(active_lim.remaining_capacity * cpo, 2)
                    headroom = min(headroom, cap_spend)

        if headroom <= 0.0 and not reasons:
            reasons.append("zero_effective_headroom")

        results.append(
            EvaluatedCandidate(
                scope_id=scope_id,
                ad_id=ad_id,
                delivery_ids=dids,
                metrics=pm,
                is_eligible=(len(reasons) == 0),
                exclusion_reasons=reasons,
                scope_cap_usd=round(scope_cap, 2),
                ad_cap_usd=round(ad_cap, 2) if ad_cap is not None else None,
                capacity_cap_usd=cap_spend,
                effective_headroom_usd=round(max(0.0, headroom), 2),
                active_limit=active_lim,
                pooled_from_ab=pooled_ab_id,
            )
        )

    return results

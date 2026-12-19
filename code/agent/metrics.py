"""Pure deterministic metric engine with strict internal/output status semantics.

Zero database I/O and zero LLM calls. All metrics are recomputed directly from raw
counts (spend, impressions, clicks, qualifying outcomes, secondary numerator/denominator,
review windows) using exact rational arithmetic (`fractions.Fraction`) for threshold checks.
"""

from __future__ import annotations

import math
from datetime import date
from fractions import Fraction
from typing import Literal, Optional

from agent.schemas import (
    AdLimitSnapshot,
    CaseBundle,
    ComputedMetric,
    DecisionMetricItem,
    DeliveryRecord,
    InternalMetricStatus,
    OutcomeSnapshot,
    OutputMetricStatus,
    PlacementMetrics,
    PrimaryMetricOutput,
    RequestRecord,
    ScopeRef,
    SecondaryEvaluation,
    SecondaryMetricOutput,
    SecondarySnapshot,
    VideoSegmentRecord,
)


def _compare_fraction(num: int, den: int, operator: Literal["<=", ">="], limit_pct: float) -> bool:
    """Exact rational comparison of `(num / den) * 100` against `limit_pct`."""
    lhs = Fraction(num * 100, den)
    rhs = Fraction(str(limit_pct))
    if operator == "<=":
        return lhs <= rhs
    if operator == ">=":
        return lhs >= rhs
    raise ValueError(f"Unsupported secondary operator: {operator}")


def compute_ctr(clicks: int, impressions: int) -> ComputedMetric:
    """Compute click-through rate (%) from raw clicks and impressions.

    Zero impressions -> `undefined` (`value=None`, `output_status='unavailable'`), NOT 0.
    """
    if impressions <= 0:
        return ComputedMetric(
            name="ctr",
            value=None,
            unit="percent",
            internal_status=InternalMetricStatus.UNDEFINED,
            output_status=OutputMetricStatus.UNAVAILABLE,
            reason="Zero impressions; CTR is mathematically undefined.",
            numerator=clicks,
            denominator=impressions,
        )
    rate_pct = round(100.0 * clicks / impressions, 4)
    return ComputedMetric(
        name="ctr",
        value=rate_pct,
        unit="percent",
        internal_status=InternalMetricStatus.MEASURED,
        output_status=OutputMetricStatus.CONFIRMED,
        reason=f"{clicks}/{impressions} clicks per impression.",
        numerator=clicks,
        denominator=impressions,
    )


def compute_secondary_metric(
    snapshot: Optional[SecondarySnapshot],
    metric_name: str,
    operator: Literal["<=", ">="],
    limit_pct: float,
    as_of: str,
    uncertainty_audit: Optional[dict] = None,
    allow_provisional_funding: bool = False,
) -> SecondaryEvaluation:
    """Evaluate a placement's secondary metric and compliance status.

    Hard Rule 4.7:
    - Missing report -> `missing` (`unavailable`), `meets_limit=None`, NOT compliant.
    - Zero denominator -> `undefined` (`unavailable`), `meets_limit=None`, NOT compliant.
    - Pending (`numerator is None`) -> `provisional` (`pending`), `meets_limit=None`, NOT compliant
      (unless a fixed-cohort worst-case mathematical audit is explicitly requested and bounds
      every possible final value within the limit).
    - Open/immature review window (`days_since_delivery < window_days`, or `settles_on > as_of`)
      -> `provisional` (`partial_window` if numeric count exists else `pending`), `meets_limit=None`,
      NOT compliant.
    - Settled, mature, in-cutoff -> `measured` (`confirmed`), `meets_limit` evaluated via exact
      rational comparison; compliance established iff `meets_limit is True`.
    """
    if snapshot is None:
        return SecondaryEvaluation(
            metric=ComputedMetric(
                name=metric_name,
                value=None,
                unit="percent",
                internal_status=InternalMetricStatus.MISSING,
                output_status=OutputMetricStatus.UNAVAILABLE,
                reason="No in-cutoff secondary report exists for this delivery and metric.",
            ),
            operator=operator,
            limit_pct=limit_pct,
            meets_limit=None,
            establishes_compliance=False,
        )

    if snapshot.denominator is None or snapshot.denominator <= 0:
        return SecondaryEvaluation(
            metric=ComputedMetric(
                name=snapshot.metric,
                value=None,
                unit="percent",
                internal_status=InternalMetricStatus.UNDEFINED,
                output_status=OutputMetricStatus.UNAVAILABLE,
                reason="Secondary denominator is zero or missing; rate is mathematically undefined.",
                source_id=snapshot.report_id,
                numerator=snapshot.numerator,
                denominator=snapshot.denominator,
                window_days=snapshot.window_days,
                days_since_delivery=snapshot.days_since_delivery,
            ),
            operator=operator,
            limit_pct=limit_pct,
            meets_limit=None,
            establishes_compliance=False,
        )

    # Recompute days elapsed from raw dates to guard against stale cached fields
    days_elapsed = (date.fromisoformat(snapshot.reported_on) - date.fromisoformat(snapshot.delivery_date)).days

    # Case A: Pending snapshot (numerator IS NULL)
    if snapshot.numerator is None:
        # Check whether the request explicitly supplied a fixed-cohort worst-case audit for this cohort
        if (
            uncertainty_audit is not None
            and uncertainty_audit.get("cohort_size") == snapshot.denominator
            and uncertainty_audit.get("require_worst_case_within_limit")
        ):
            cohort = int(uncertainty_audit["cohort_size"])
            observed = int(uncertainty_audit["observed_events"])
            unresolved = int(uncertainty_audit["unresolved"])
            max_per = int(uncertainty_audit.get("max_events_per_unresolved", 1))
            worst_num = observed + unresolved * max_per
            best_pct = round(100.0 * observed / cohort, 2)
            worst_pct = round(100.0 * worst_num / cohort, 2)
            # Maximum total events allowed under `<= limit_pct`
            limit_frac = Fraction(str(limit_pct))
            max_allowed_total = int((limit_frac * cohort) // 100)
            max_tolerable_additional = max(0, max_allowed_total - observed) if operator == "<=" else None
            worst_passes = _compare_fraction(worst_num, cohort, operator, limit_pct)
            return SecondaryEvaluation(
                metric=ComputedMetric(
                    name=snapshot.metric,
                    value=None,
                    unit="percent",
                    internal_status=InternalMetricStatus.PROVISIONAL,
                    output_status=OutputMetricStatus.PENDING,
                    reason=(
                        f"Pending settlement ({snapshot.settles_on}); fixed {cohort}-unit audit shows "
                        f"{observed} events in {uncertainty_audit['adjudicated']} adjudicated, "
                        f"{unresolved} unresolved -> best-case {best_pct}%, worst-case {worst_pct}%."
                    ),
                    source_id=snapshot.report_id,
                    settles_on=snapshot.settles_on,
                    numerator=None,
                    denominator=cohort,
                    window_days=snapshot.window_days,
                    days_since_delivery=days_elapsed,
                ),
                operator=operator,
                limit_pct=limit_pct,
                meets_limit=worst_passes,
                establishes_compliance=bool(worst_passes),
                best_case_pct=best_pct,
                worst_case_pct=worst_pct,
                max_tolerable_additional=max_tolerable_additional,
                compliance_basis="worst_case_cohort_bound",
            )

        return SecondaryEvaluation(
            metric=ComputedMetric(
                name=snapshot.metric,
                value=None,
                unit="percent",
                internal_status=InternalMetricStatus.PROVISIONAL,
                output_status=OutputMetricStatus.PENDING,
                reason=(
                    f"Secondary report {snapshot.report_id} is pending at as_of={as_of} "
                    f"(settles_on={snapshot.settles_on})."
                ),
                source_id=snapshot.report_id,
                settles_on=snapshot.settles_on,
                numerator=None,
                denominator=snapshot.denominator,
                window_days=snapshot.window_days,
                days_since_delivery=days_elapsed,
            ),
            operator=operator,
            limit_pct=limit_pct,
            meets_limit=None,
            establishes_compliance=False,
        )

    # Case B: Numeric count present, but review window is still open / immature
    window_immature = days_elapsed < snapshot.window_days or (
        snapshot.settles_on is not None and snapshot.settles_on > as_of
    )
    rate_pct = round(100.0 * snapshot.numerator / snapshot.denominator, 2)
    if window_immature:
        return SecondaryEvaluation(
            metric=ComputedMetric(
                name=snapshot.metric,
                value=rate_pct,
                unit="percent",
                internal_status=InternalMetricStatus.PROVISIONAL,
                output_status=OutputMetricStatus.PARTIAL_WINDOW,
                reason=(
                    f"Observation window incomplete ({days_elapsed}d elapsed < {snapshot.window_days}d required; "
                    f"settles_on={snapshot.settles_on}). Value is provisional and does NOT establish compliance."
                ),
                source_id=snapshot.report_id,
                settles_on=snapshot.settles_on,
                numerator=snapshot.numerator,
                denominator=snapshot.denominator,
                window_days=snapshot.window_days,
                days_since_delivery=days_elapsed,
            ),
            operator=operator,
            limit_pct=limit_pct,
            meets_limit=None,
            establishes_compliance=bool(allow_provisional_funding),
        )

    # Case C: Complete, mature, in-cutoff measurement
    meets = _compare_fraction(snapshot.numerator, snapshot.denominator, operator, limit_pct)
    return SecondaryEvaluation(
        metric=ComputedMetric(
            name=snapshot.metric,
            value=rate_pct,
            unit="percent",
            internal_status=InternalMetricStatus.MEASURED,
            output_status=OutputMetricStatus.CONFIRMED,
            reason=(
                f"Settled {snapshot.window_days}-day rate: {snapshot.numerator}/{snapshot.denominator} = "
                f"{rate_pct}% ({operator} {limit_pct}% -> {'PASS' if meets else 'FAIL'})."
            ),
            source_id=snapshot.report_id,
            settles_on=snapshot.settles_on,
            numerator=snapshot.numerator,
            denominator=snapshot.denominator,
            window_days=snapshot.window_days,
            days_since_delivery=days_elapsed,
        ),
        operator=operator,
        limit_pct=limit_pct,
        meets_limit=meets,
        establishes_compliance=meets,
    )


def compute_primary_metric(
    request: RequestRecord,
    delivery: DeliveryRecord,
    outcome: Optional[OutcomeSnapshot],
    active_limit: Optional[AdLimitSnapshot] = None,
) -> tuple[ComputedMetric, dict[str, Optional[float | int]]]:
    """Compute the client's primary objective metric from raw spend & outcome counts.

    Returns `(ComputedMetric, extras)` where `extras` carries optional projection fields
    (`projected_outcomes`, `projected_net_value_usd`, `net_value_per_dollar`,
    `unit_contribution_usd`, `reservation_price_usd`).
    """
    obj = request.objective
    unit = "count" if obj == "max_confirmed_outcomes" else "USD"
    extras: dict[str, Optional[float | int]] = {
        "projected_outcomes": None,
        "projected_net_value_usd": None,
        "net_value_per_dollar": None,
        "unit_contribution_usd": None,
        "reservation_price_usd": None,
    }

    if outcome is None or outcome.is_non_comparable_extract:
        reason = (
            "Outcome report is a non-comparable extract (not qualifying outcome)."
            if outcome is not None
            else f"No in-cutoff outcome report found for success_event='{request.success_event}'."
        )
        return (
            ComputedMetric(
                name=obj,
                value=None,
                unit=unit,
                internal_status=InternalMetricStatus.MISSING,
                output_status=OutputMetricStatus.UNAVAILABLE,
                reason=reason,
                source_id=outcome.report_id if outcome else None,
                spend_usd=delivery.spend_usd,
                qualifying_outcomes=None,
            ),
            extras,
        )

    if outcome.count is None or outcome.definition_category == "open_qualification_review":
        return (
            ComputedMetric(
                name=obj,
                value=None,
                unit=unit,
                internal_status=InternalMetricStatus.PROVISIONAL,
                output_status=OutputMetricStatus.PENDING,
                reason=f"Outcome report {outcome.report_id} is pending (settles_on={outcome.settles_on}).",
                source_id=outcome.report_id,
                settles_on=outcome.settles_on,
                spend_usd=delivery.spend_usd,
                qualifying_outcomes=None,
            ),
            extras,
        )

    q_out = outcome.count
    spend = delivery.spend_usd

    # Objective 1: cost_per_outcome
    if obj == "cost_per_outcome":
        if q_out <= 0:
            return (
                ComputedMetric(
                    name=obj,
                    value=None,
                    unit="USD",
                    internal_status=InternalMetricStatus.UNDEFINED,
                    output_status=OutputMetricStatus.UNAVAILABLE,
                    reason="Zero qualifying outcomes; cost_per_outcome is mathematically undefined.",
                    source_id=outcome.report_id,
                    spend_usd=spend,
                    qualifying_outcomes=q_out,
                ),
                extras,
            )
        cpo = round(spend / q_out, 2)
        return (
            ComputedMetric(
                name=obj,
                value=cpo,
                unit="USD",
                internal_status=InternalMetricStatus.MEASURED,
                output_status=OutputMetricStatus.CONFIRMED,
                reason=f"${spend:.2f} / {q_out} qualifying outcomes = ${cpo:.2f}/outcome.",
                source_id=outcome.report_id,
                spend_usd=spend,
                qualifying_outcomes=q_out,
            ),
            extras,
        )

    # Objective 2: max_confirmed_outcomes
    if obj == "max_confirmed_outcomes":
        if (
            request.is_indivisible_block
            and active_limit is not None
            and active_limit.is_indivisible_block
            and active_limit.indivisible_block_price_usd is not None
        ):
            block_price = active_limit.indivisible_block_price_usd
            extras["reservation_price_usd"] = block_price
            if spend <= 0:
                return (
                    ComputedMetric(
                        name=obj,
                        value=None,
                        unit="count",
                        internal_status=InternalMetricStatus.UNDEFINED,
                        output_status=OutputMetricStatus.UNAVAILABLE,
                        reason="Zero historical spend; cannot project block outcomes.",
                        source_id=outcome.report_id,
                        spend_usd=spend,
                        qualifying_outcomes=q_out,
                    ),
                    extras,
                )
            # Exact floor(quoted_budget * outcomes / historical_spend) per request formula
            proj = math.floor(Fraction(str(block_price)) * q_out / Fraction(str(spend)))
            extras["projected_outcomes"] = proj
            return (
                ComputedMetric(
                    name=obj,
                    value=proj,
                    unit="count",
                    internal_status=InternalMetricStatus.MEASURED,
                    output_status=OutputMetricStatus.PROJECTED,
                    reason=(
                        f"Projected block outcomes: floor(${block_price:.2f} / ${spend:.2f} * {q_out}) = {proj} "
                        f"(historical confirmed={q_out})."
                    ),
                    source_id=outcome.report_id,
                    spend_usd=spend,
                    qualifying_outcomes=q_out,
                ),
                extras,
            )

        return (
            ComputedMetric(
                name=obj,
                value=q_out,
                unit="count",
                internal_status=InternalMetricStatus.MEASURED,
                output_status=OutputMetricStatus.CONFIRMED,
                reason=f"{q_out} confirmed qualifying outcomes on ${spend:.2f} spend.",
                source_id=outcome.report_id,
                spend_usd=spend,
                qualifying_outcomes=q_out,
            ),
            extras,
        )

    # Objective 3: net_value
    # Determine unit contribution source (priority: active ad_limits -> question terms -> CSV outcome_value_usd)
    unit_contrib: Optional[float] = None
    if active_limit is not None and active_limit.parsed_contribution_usd is not None:
        unit_contrib = active_limit.parsed_contribution_usd
    elif delivery.ad_id in request.active_question_contributions:
        unit_contrib = request.active_question_contributions[delivery.ad_id]
    elif request.outcome_value_usd is not None:
        unit_contrib = request.outcome_value_usd

    extras["unit_contribution_usd"] = unit_contrib
    if unit_contrib is None:
        return (
            ComputedMetric(
                name=obj,
                value=None,
                unit="USD",
                internal_status=InternalMetricStatus.MISSING,
                output_status=OutputMetricStatus.UNAVAILABLE,
                reason="Unit outcome value / signed contribution is missing for net_value calculation.",
                source_id=outcome.report_id,
                spend_usd=spend,
                qualifying_outcomes=q_out,
            ),
            extras,
        )

    incentive = request.incentive_cost_usd or 0.0
    net_unit_contrib = unit_contrib - incentive

    # Full-budget reservation alternative projection (e.g., case_59, case_145, case_245, etc.)
    if request.is_full_budget_alternative:
        res_price = (
            active_limit.max_spend_usd
            if (active_limit is not None and active_limit.max_spend_usd is not None)
            else request.budget_usd
        )
        extras["reservation_price_usd"] = res_price
        if spend <= 0:
            return (
                ComputedMetric(
                    name=obj,
                    value=None,
                    unit="USD",
                    internal_status=InternalMetricStatus.UNDEFINED,
                    output_status=OutputMetricStatus.UNAVAILABLE,
                    reason="Zero historical spend; cannot project full-budget net value.",
                    source_id=outcome.report_id,
                    spend_usd=spend,
                    qualifying_outcomes=q_out,
                ),
                extras,
            )
        proj_out = math.floor(Fraction(str(res_price)) * q_out / Fraction(str(spend)))
        proj_nv = round(proj_out * net_unit_contrib - res_price, 2)
        extras["projected_outcomes"] = proj_out
        extras["projected_net_value_usd"] = proj_nv
        extras["net_value_per_dollar"] = round(proj_nv / res_price, 4) if res_price > 0 else None
        return (
            ComputedMetric(
                name=obj,
                value=proj_nv,
                unit="USD",
                internal_status=InternalMetricStatus.MEASURED,
                output_status=OutputMetricStatus.PROJECTED,
                reason=(
                    f"Projected full-block net value: floor(${res_price:.2f} * {q_out}/${spend:.2f})={proj_out} outcomes "
                    f"* (${unit_contrib:.2f} - ${incentive:.2f}) - ${res_price:.2f} = ${proj_nv:.2f}."
                ),
                source_id=outcome.report_id,
                spend_usd=spend,
                qualifying_outcomes=q_out,
            ),
            extras,
        )

    # Standard historical net_value = outcomes * net_unit_contrib - spend_usd
    nv = round(q_out * net_unit_contrib - spend, 2)
    extras["net_value_per_dollar"] = round(nv / spend, 4) if spend > 0 else None
    return (
        ComputedMetric(
            name=obj,
            value=nv,
            unit="USD",
            internal_status=InternalMetricStatus.MEASURED,
            output_status=OutputMetricStatus.CONFIRMED,
            reason=f"({q_out} * ${net_unit_contrib:.2f}) - ${spend:.2f} = ${nv:.2f}.",
            source_id=outcome.report_id,
            spend_usd=spend,
            qualifying_outcomes=q_out,
        ),
        extras,
    )


def evaluate_placement_metrics(bundle: CaseBundle, delivery_id: str) -> PlacementMetrics:
    """Compute complete primary, secondary, and CTR metrics for one delivery in a CaseBundle."""
    delivery = bundle.deliveries[delivery_id]
    outcome = bundle.latest_outcomes.get(delivery_id)
    secondary_snap = bundle.latest_secondaries.get(delivery_id)
    active_limit = bundle.active_ad_limits.get((delivery.scope_id, delivery.ad_id))

    ctr = compute_ctr(delivery.clicks, delivery.impressions)
    primary, extras = compute_primary_metric(bundle.request, delivery, outcome, active_limit)

    # Apply uncertainty_audit ONLY to the matching pending cohort delivery (e.g. Spanish delivery in case_642/643)
    ua = bundle.request.uncertainty_audit
    apply_ua = None
    if ua is not None and secondary_snap is not None and secondary_snap.numerator is None:
        if secondary_snap.denominator == ua.get("cohort_size"):
            apply_ua = ua

    secondary = compute_secondary_metric(
        snapshot=secondary_snap,
        metric_name=bundle.request.secondary_metric,
        operator=bundle.request.secondary_operator,
        limit_pct=bundle.request.secondary_limit_pct,
        as_of=bundle.request.as_of,
        uncertainty_audit=apply_ua,
        allow_provisional_funding=False,
    )

    return PlacementMetrics(
        delivery_id=delivery.delivery_id,
        ad_id=delivery.ad_id,
        scope_id=delivery.scope_id,
        spend_usd=delivery.spend_usd,
        impressions=delivery.impressions,
        clicks=delivery.clicks,
        ctr=ctr,
        primary=primary,
        secondary=secondary,
        qualifying_outcomes=outcome.count if (outcome and not outcome.is_non_comparable_extract) else None,
        projected_outcomes=extras["projected_outcomes"],
        projected_net_value_usd=extras["projected_net_value_usd"],
        net_value_per_dollar=extras["net_value_per_dollar"],
        unit_contribution_usd=extras["unit_contribution_usd"],
        reservation_price_usd=extras["reservation_price_usd"],
    )


def pool_arm_metrics(bundle: CaseBundle, delivery_ids: list[str]) -> PlacementMetrics:
    """Pool raw counts across multiple poolable deliveries of the same A/B arm.

    Sums raw spend, impressions, clicks, qualifying outcomes, and secondary numerator/denominator
    before recomputing rates — never averages delivery-level rates.
    """
    if not delivery_ids:
        raise ValueError("Cannot pool empty delivery_ids list.")
    if len(delivery_ids) == 1:
        return evaluate_placement_metrics(bundle, delivery_ids[0])

    dels = [bundle.deliveries[did] for did in delivery_ids]
    first = dels[0]
    pooled_delivery = DeliveryRecord(
        delivery_id="+".join(delivery_ids),
        scope_id=first.scope_id,
        ad_id=first.ad_id,
        case_id=first.case_id,
        campaign_id=first.campaign_id,
        ad_source=first.ad_source,
        delivery_date=max(d.delivery_date for d in dels),
        impressions=sum(d.impressions for d in dels),
        clicks=sum(d.clicks for d in dels),
        interactions=sum(d.interactions or 0 for d in dels),
        video_starts=sum(d.video_starts or 0 for d in dels) if any(d.video_starts is not None for d in dels) else None,
        spend_usd=round(sum(d.spend_usd for d in dels), 2),
        is_multi_delivery_scope_ad=True,
    )

    # Pool outcomes only if every delivery has an in-cutoff settled outcome
    outs = [bundle.latest_outcomes.get(did) for did in delivery_ids]
    pooled_outcome: Optional[OutcomeSnapshot]
    if any(o is None or o.is_non_comparable_extract for o in outs):
        pooled_outcome = None
    elif any(o.count is None or o.definition_category == "open_qualification_review" for o in outs if o is not None):
        pending_o = next(o for o in outs if o is not None and (o.count is None or o.definition_category == "open_qualification_review"))
        pooled_outcome = OutcomeSnapshot(
            report_id="+".join(o.report_id for o in outs if o is not None),
            delivery_id=pooled_delivery.delivery_id,
            event=pending_o.event,
            stage="outcome",
            count=None,
            reported_on=max(o.reported_on for o in outs if o is not None),
            settles_on=pending_o.settles_on,
            definition_category=pending_o.definition_category,
        )
    else:
        pooled_outcome = OutcomeSnapshot(
            report_id="+".join(o.report_id for o in outs if o is not None),
            delivery_id=pooled_delivery.delivery_id,
            event=outs[0].event,  # type: ignore[union-attr]
            stage="outcome",
            count=sum(int(o.count) for o in outs if o is not None and o.count is not None),
            reported_on=max(o.reported_on for o in outs if o is not None),
        )

    # Pool secondaries from raw numerators and denominators
    secs = [bundle.latest_secondaries.get(did) for did in delivery_ids]
    pooled_sec: Optional[SecondarySnapshot]
    if any(s is None for s in secs):
        pooled_sec = None
    elif any(s.numerator is None for s in secs if s is not None):
        pend_s = next(s for s in secs if s is not None and s.numerator is None)
        pooled_sec = SecondarySnapshot(
            report_id="+".join(s.report_id for s in secs if s is not None),
            delivery_id=pooled_delivery.delivery_id,
            metric=pend_s.metric,
            numerator=None,
            denominator=sum(int(s.denominator or 0) for s in secs if s is not None),
            window_days=max(s.window_days for s in secs if s is not None),
            reported_on=max(s.reported_on for s in secs if s is not None),
            settles_on=pend_s.settles_on,
            delivery_date=pooled_delivery.delivery_date,
            days_since_delivery=min(s.days_since_delivery for s in secs if s is not None),
        )
    else:
        min_elapsed = min(
            (date.fromisoformat(s.reported_on) - date.fromisoformat(s.delivery_date)).days
            for s in secs
            if s is not None
        )
        rep_date = max(s.reported_on for s in secs if s is not None)
        # Preserve the tightest (minimum) maturity window across pooled deliveries
        eff_deliv_date = date.fromordinal(date.fromisoformat(rep_date).toordinal() - min_elapsed).isoformat()
        pooled_sec = SecondarySnapshot(
            report_id="+".join(s.report_id for s in secs if s is not None),
            delivery_id=pooled_delivery.delivery_id,
            metric=secs[0].metric,  # type: ignore[union-attr]
            numerator=sum(int(s.numerator) for s in secs if s is not None and s.numerator is not None),
            denominator=sum(int(s.denominator) for s in secs if s is not None and s.denominator is not None),
            window_days=max(s.window_days for s in secs if s is not None),
            reported_on=rep_date,
            settles_on=None,
            delivery_date=eff_deliv_date,
            days_since_delivery=min_elapsed,
        )

    active_limit = bundle.active_ad_limits.get((first.scope_id, first.ad_id))
    ctr = compute_ctr(pooled_delivery.clicks, pooled_delivery.impressions)
    primary, extras = compute_primary_metric(bundle.request, pooled_delivery, pooled_outcome, active_limit)
    secondary = compute_secondary_metric(
        snapshot=pooled_sec,
        metric_name=bundle.request.secondary_metric,
        operator=bundle.request.secondary_operator,
        limit_pct=bundle.request.secondary_limit_pct,
        as_of=bundle.request.as_of,
    )
    return PlacementMetrics(
        delivery_id=pooled_delivery.delivery_id,
        ad_id=pooled_delivery.ad_id,
        scope_id=pooled_delivery.scope_id,
        spend_usd=pooled_delivery.spend_usd,
        impressions=pooled_delivery.impressions,
        clicks=pooled_delivery.clicks,
        ctr=ctr,
        primary=primary,
        secondary=secondary,
        qualifying_outcomes=pooled_outcome.count if pooled_outcome else None,
        projected_outcomes=extras["projected_outcomes"],
        projected_net_value_usd=extras["projected_net_value_usd"],
        net_value_per_dollar=extras["net_value_per_dollar"],
        unit_contribution_usd=extras["unit_contribution_usd"],
        reservation_price_usd=extras["reservation_price_usd"],
    )


def compute_video_segment_rates(seg: VideoSegmentRecord) -> dict[str, Optional[float]]:
    """Compute segment retention and CTA clicks per 100 playbacks from raw segment counts."""
    if seg.playbacks_at_start <= 0:
        return {"retention_pct": None, "cta_clicks_per_100_starts": None}
    ret_pct = round(100.0 * seg.playbacks_at_end / seg.playbacks_at_start, 2)
    cta_per_100 = (
        round(100.0 * seg.cta_clicks / seg.playbacks_at_start, 2) if seg.cta_clicks is not None else None
    )
    return {"retention_pct": ret_pct, "cta_clicks_per_100_starts": cta_per_100}


def to_decision_metric_item(pm: PlacementMetrics) -> DecisionMetricItem:
    """Convert internal PlacementMetrics into the official `dataset/output_json.md` schema."""
    prim_val = pm.primary.value
    if pm.primary.unit == "count" and prim_val is not None:
        prim_val = int(prim_val)
    sec_out = SecondaryMetricOutput(
        name=pm.secondary.metric.name,
        value=pm.secondary.metric.value,
        unit=pm.secondary.metric.unit,
        status=pm.secondary.metric.output_status,
        operator=pm.secondary.operator,
        limit=pm.secondary.limit_pct,
        meets_limit=pm.secondary.meets_limit,
        numerator=pm.secondary.metric.numerator,
        denominator=pm.secondary.metric.denominator,
        best_case_value=pm.secondary.best_case_pct,
        worst_case_value=pm.secondary.worst_case_pct,
    )
    return DecisionMetricItem(
        ad_variant_id=pm.ad_id,
        scope=ScopeRef(scope_id=pm.scope_id),
        spend_usd=pm.spend_usd,
        qualifying_outcomes=pm.qualifying_outcomes,
        primary=PrimaryMetricOutput(
            name=pm.primary.name,
            value=prim_val,
            unit=pm.primary.unit,
            status=pm.primary.output_status,
        ),
        secondary=sec_out,
    )

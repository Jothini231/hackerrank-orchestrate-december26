"""Phase 3 completed A/B analysis, peer benchmark comparability, and proposed test design.

Hard Rules 4.9, 4.10, 4.11, 4.12:
- Attribution honesty: credit an isolated creative element ONLY when `ab.is_isolating` is True.
- Multi-delivery A/B arms: pool raw counts ONLY when `ab.poolability == 'poolable'`.
- Language comparisons: explicitly report both `ad_copy_language` and `audience_language`.
- Peer benchmarks: performance benchmarks ONLY when goal, audience, and window are comparable.
- Proposed tests: state arms, single varied element, held_fixed list, decision_rule on BOTH
  primary and secondary metrics, plus exact deterministic cost/budget/capacity/deadline feasibility
  when specified (keeping `unallocated_budget_usd` strictly rollout-only).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from agent.allocator import AllocationDecision
from agent.creative import VideoWindowSummary, analyze_video_delivery, format_ms_range
from agent.metrics import evaluate_placement_metrics, pool_arm_metrics
from agent.schemas import (
    ABTestRecord,
    CaseBundle,
    ComparisonItem,
    CreativeRecommendationItem,
    PeerBenchmarkRecord,
    PlacementMetrics,
)


@dataclass
class CompletedABAnalysis:
    """Structured analysis of one completed A/B test."""

    comparison_id: str
    arm_01_ad_id: str
    arm_02_ad_id: str
    arm_01_deliveries: list[str]
    arm_02_deliveries: list[str]
    arm_01_metrics: PlacementMetrics
    arm_02_metrics: Optional[PlacementMetrics]  # None if non-poolable multi-delivery arm
    arm_02_delivery_metrics: list[PlacementMetrics]
    is_isolating: bool
    isolation_reason: str
    poolability: str
    poolability_reason: str
    varied: list[str]
    held_fixed: list[str]
    finding: str
    comparison_item: ComparisonItem


@dataclass
class PeerComparabilityResult:
    """Comparability audit of one peer benchmark delivery against the client request."""

    delivery_id: str
    ad_id: str
    brand: str
    is_comparable_benchmark: bool
    goal_match: bool
    audience_match: bool
    window_match: bool
    reasons: list[str] = field(default_factory=list)


@dataclass
class TestSlotFeasibility:
    """Deterministic cost, capacity, and timeline feasibility for one proposed test slot."""

    slot_name: str
    estimated_cost_usd: float
    available_for_test_usd: float
    fits_budget: bool
    surplus_or_shortfall_usd: float
    affordable_per_arm_usd: Optional[float] = None
    required_per_arm: Optional[int] = None
    available_per_arm: Optional[int] = None
    fits_capacity: Optional[bool] = None
    start_date: Optional[str] = None
    delivery_days: Optional[int] = None
    review_days: Optional[int] = None
    result_date: Optional[str] = None
    deadline_date: Optional[str] = None
    fits_deadline: Optional[bool] = None
    is_feasible: bool = True
    source_id: Optional[str] = None


def _fmt_pm(pm: PlacementMetrics) -> str:
    p = pm.primary
    s = pm.secondary
    p_str = (
        f"${p.value:.2f}/outcome"
        if (p.name == "cost_per_outcome" and p.value is not None)
        else (
            f"${p.value:.2f} net value"
            if (p.name == "net_value" and p.value is not None)
            else (
                f"{int(p.value)} outcomes"
                if (p.name == "max_confirmed_outcomes" and p.value is not None)
                else f"{p.output_status.value}"
            )
        )
    )
    if s.metric.value is not None:
        s_str = (
            f"{s.metric.value:.2f}% ({s.metric.numerator}/{s.metric.denominator}, "
            f"{'passes' if s.establishes_compliance else 'fails'} {s.operator} {s.limit_pct:g}%)"
        )
    else:
        s_str = f"{s.metric.output_status.value} (settles {s.metric.settles_on or 'unknown'})"
    out_cnt = pm.qualifying_outcomes if pm.qualifying_outcomes is not None else "pending"
    return f"${pm.spend_usd:.2f} spend, {out_cnt} outcomes ({p_str}), secondary {s_str}"


def _derive_varied_and_fixed(bundle: CaseBundle, ab: ABTestRecord) -> tuple[list[str], list[str]]:
    """Build truthful `varied` and `held_fixed` lists from actual catalog, video windows, and ab_tests text."""
    ad1 = bundle.ads[ab.arm_01_ad_id]
    ad2 = bundle.ads[ab.arm_02_ad_id]
    varied: list[str] = []

    if ab.diff_copy_language:
        sc = bundle.scopes[bundle.deliveries[ab.arm_01_deliveries[0]].scope_id]
        varied.append(
            f"ad copy language ({ad1.ad_copy_language} vs {ad2.ad_copy_language}; "
            f"audience language setting: {sc.audience_language_raw or 'unspecified'})"
        )
    elif ab.diff_copy:
        varied.append("ad copy wording/opening")

    if ab.diff_cta:
        varied.append(f"CTA button ({ad1.cta_raw or 'none'} vs {ad2.cta_raw or 'none'})")

    if ab.diff_media:
        if ad1.media_type != ad2.media_type:
            varied.append(f"media format ({ad1.media_type} vs {ad2.media_type})")
        else:
            varied.append("creative visual asset")

    if ab.diff_video_window:
        v1 = analyze_video_delivery(bundle, ab.arm_01_deliveries[0])
        v2 = analyze_video_delivery(bundle, ab.arm_02_deliveries[0])
        w1 = v1.window_label if v1 else "none"
        w2 = v2.window_label if v2 else "none"
        varied.append(f"played video window ({w1} vs {w2})")

    if ab.multi_change_in_text and len(varied) <= 1:
        varied.append("additional creative/destination differences noted in test handoff")

    if not varied:
        varied.append("creative presentation")

    held_fixed: list[str] = []
    if ab.same_scope:
        sc = bundle.scopes[bundle.deliveries[ab.arm_01_deliveries[0]].scope_id]
        held_fixed.extend([f"{sc.region or sc.country} audience", f"{sc.platform} {sc.channel} placement"])
    if not ab.diff_copy and not ab.diff_copy_language:
        held_fixed.append("ad copy")
    if not ab.diff_cta:
        held_fixed.append("CTA")
    if not ab.diff_media and not ab.diff_video_window:
        held_fixed.append("media asset")
    held_fixed.extend(["offer", "delivery dates"])

    return varied, held_fixed


def analyze_completed_ab_tests(bundle: CaseBundle) -> list[CompletedABAnalysis]:
    """Analyze every in-cutoff completed A/B test with strict attribution and pooling honesty."""
    analyses: list[CompletedABAnalysis] = []

    for ab in bundle.ab_tests:
        arm1_pm = (
            pool_arm_metrics(bundle, ab.arm_01_deliveries)
            if len(ab.arm_01_deliveries) == 1 or ab.poolability == "poolable"
            else evaluate_placement_metrics(bundle, ab.arm_01_deliveries[0])
        )
        arm2_indiv = [evaluate_placement_metrics(bundle, did) for did in ab.arm_02_deliveries]
        if len(ab.arm_02_deliveries) == 1:
            arm2_pm: Optional[PlacementMetrics] = arm2_indiv[0]
        elif ab.poolability == "poolable":
            arm2_pm = pool_arm_metrics(bundle, ab.arm_02_deliveries)
        else:
            arm2_pm = None  # Never blindly pool non-poolable deliveries

        varied, held_fixed = _derive_varied_and_fixed(bundle, ab)

        parts = [
            f"arm_01 ({ab.arm_01_ad_id}, {','.join(ab.arm_01_deliveries)}): {_fmt_pm(arm1_pm)}."
        ]
        if arm2_pm is not None:
            pool_note = (
                f" [pooled across reconciled deliveries {','.join(ab.arm_02_deliveries)}]"
                if len(ab.arm_02_deliveries) > 1
                else ""
            )
            parts.append(f"arm_02 ({ab.arm_02_ad_id}{pool_note}): {_fmt_pm(arm2_pm)}.")
        else:
            indiv_desc = "; ".join(f"{pm.delivery_id} (scope {pm.scope_id}): {_fmt_pm(pm)}" for pm in arm2_indiv)
            parts.append(
                f"arm_02 ({ab.arm_02_ad_id}) NOT pooled ({ab.poolability_reason}): {indiv_desc}."
            )

        if ab.diff_copy_language:
            ad1 = bundle.ads[ab.arm_01_ad_id]
            ad2 = bundle.ads[ab.arm_02_ad_id]
            sc = bundle.scopes[bundle.deliveries[ab.arm_01_deliveries[0]].scope_id]
            parts.append(
                f"Language check: copy varied {ad1.ad_copy_language}->{ad2.ad_copy_language} "
                f"within audience language {sc.audience_language_raw}."
            )

        if ab.is_isolating:
            parts.append(f"Clean isolated comparison of {', '.join(varied)}.")
        else:
            parts.append(
                f"Whole-ad comparison only (NOT element-isolating: {ab.isolation_reason})."
            )

        finding = " ".join(parts)
        comp_item = ComparisonItem(
            status="analyzed",
            comparison_id=ab.comparison_id,
            arms=["arm_01", "arm_02"],
            varied=varied,
            held_fixed=held_fixed,
            finding=finding,
        )
        analyses.append(
            CompletedABAnalysis(
                comparison_id=ab.comparison_id,
                arm_01_ad_id=ab.arm_01_ad_id,
                arm_02_ad_id=ab.arm_02_ad_id,
                arm_01_deliveries=list(ab.arm_01_deliveries),
                arm_02_deliveries=list(ab.arm_02_deliveries),
                arm_01_metrics=arm1_pm,
                arm_02_metrics=arm2_pm,
                arm_02_delivery_metrics=arm2_indiv,
                is_isolating=ab.is_isolating,
                isolation_reason=ab.isolation_reason,
                poolability=ab.poolability,
                poolability_reason=ab.poolability_reason,
                varied=varied,
                held_fixed=held_fixed,
                finding=finding,
                comparison_item=comp_item,
            )
        )

    return analyses


def evaluate_peer_benchmarks(bundle: CaseBundle) -> list[PeerComparabilityResult]:
    """Classify each peer delivery as comparable performance benchmark vs creative idea only (Rule 4.10)."""
    req = bundle.request
    elig_scopes = [s for s in bundle.scopes.values() if s.eligible is True]
    client_windows = {
        s.window_days
        for did, s in bundle.latest_secondaries.items()
        if bundle.scopes[bundle.deliveries[did].scope_id].eligible is True
    }
    client_countries = {s.country for s in elig_scopes}
    client_regions = {(s.region or "").lower() for s in elig_scopes}
    client_langs = {s.audience_language_norm for s in elig_scopes}

    results: list[PeerComparabilityResult] = []
    for p in bundle.peer_benchmarks:
        reasons: list[str] = []

        # 1. Goal / qualifying outcome match
        goal_match = p.outcome_event == req.success_event
        if not goal_match:
            reasons.append(f"different qualifying outcome ({p.outcome_event} vs {req.success_event})")

        # 2. Audience & market comparability
        p_lang = (p.audience_language or "").split("-")[0].lower() or None
        lang_match = (p_lang is None) or (None in client_langs) or (p_lang in client_langs)
        aud_match = (
            p.country in client_countries
            and lang_match
            and ((p.region or "").lower() in client_regions or len(client_regions) == 0)
        )
        if not aud_match:
            reasons.append(
                f"different market/audience ({p.country}/{p.region}, lang={p.audience_language})"
            )

        # 3. Secondary metric & measurement window comparability
        win_match = (
            p.secondary_metric == req.secondary_metric
            and (not client_windows or p.secondary_window_days in client_windows)
        )
        if not win_match:
            reasons.append(
                f"different secondary metric/window ({p.secondary_metric}, {p.secondary_window_days}d vs "
                f"{req.secondary_metric}, {sorted(client_windows)}d)"
            )

        comparable = goal_match and aud_match and win_match
        if comparable:
            reasons.append("Goal, market/audience, and measurement window are comparable.")

        results.append(
            PeerComparabilityResult(
                delivery_id=p.delivery_id,
                ad_id=p.ad_id,
                brand=p.brand,
                is_comparable_benchmark=comparable,
                goal_match=goal_match,
                audience_match=aud_match,
                window_match=win_match,
                reasons=reasons,
            )
        )
    return results


def compute_test_feasibility(
    bundle: CaseBundle,
    unallocated_budget_usd: float,
) -> list[TestSlotFeasibility]:
    """Deterministically compute cost, capacity, and timing feasibility for priced/dated proposed tests.

    Hard Rule 4.12:
    - Cost includes both arms plus any one-time setup fee.
    - Compared strictly against `available_for_test_usd = unallocated_budget_usd` (rollout-only remainder).
    - Timing adds `ceil(required_per_arm / daily_per_arm)` delivery days + `review_days` to `start_date`
      (start date = day zero) and checks `available_per_arm >= required_per_arm` and `result_date <= deadline`.
    """
    req = bundle.request
    avail = round(float(unallocated_budget_usd), 2)
    deadline_iso = req.question_test_deadline

    # Priority 1: Structured test slot quotes in active ad_limits (single-slot or dual-slot)
    slot_specs: list[tuple[str, dict]] = []
    seen_slots: set[tuple[str, Optional[float], Optional[int], Optional[int]]] = set()
    for lim in bundle.active_ad_limits.values():
        for sl in lim.parsed_test_slots:
            sig = (sl.get("slot_name", ""), sl.get("total_cost_usd"), sl.get("required_per_arm"), sl.get("available_per_arm"))
            if sig not in seen_slots:
                seen_slots.add(sig)
                slot_specs.append((lim.limit_id, sl))

    feas_list: list[TestSlotFeasibility] = []
    if slot_specs:
        for lim_id, sl in slot_specs:
            media_arm = sl.get("media_per_arm_usd")
            setup = float(sl.get("setup_fee_usd") or 0.0)
            total_cost = sl.get("total_cost_usd")
            if total_cost is None and media_arm is not None:
                total_cost = 2.0 * float(media_arm) + setup
            total_cost = round(float(total_cost or 0.0), 2)

            fits_budget = avail + 1e-6 >= total_cost
            surplus = round(avail - total_cost, 2)
            req_arm = sl.get("required_per_arm")
            avail_arm = sl.get("available_per_arm")
            daily_arm = sl.get("daily_per_arm")
            rev_days = sl.get("review_days")
            start_iso = sl.get("start_date")

            fits_cap = (avail_arm >= req_arm) if (req_arm is not None and avail_arm is not None) else None
            deliv_days = math.ceil(req_arm / daily_arm) if (req_arm and daily_arm and daily_arm > 0) else None
            res_date_iso: Optional[str] = None
            fits_dl: Optional[bool] = None
            if start_iso and deliv_days is not None and rev_days is not None:
                res_dt = date.fromisoformat(start_iso) + timedelta(days=deliv_days + rev_days)
                res_date_iso = res_dt.isoformat()
                if deadline_iso:
                    fits_dl = res_date_iso <= deadline_iso

            is_feas = bool(
                fits_budget
                and (fits_cap is not False)
                and (fits_dl is not False)
            )
            feas_list.append(
                TestSlotFeasibility(
                    slot_name=sl.get("slot_name", "SignedTestSlot"),
                    estimated_cost_usd=total_cost,
                    available_for_test_usd=avail,
                    fits_budget=fits_budget,
                    surplus_or_shortfall_usd=surplus,
                    affordable_per_arm_usd=round(max(0.0, (avail - setup) / 2.0), 2),
                    required_per_arm=req_arm,
                    available_per_arm=avail_arm,
                    fits_capacity=fits_cap,
                    start_date=start_iso,
                    delivery_days=deliv_days,
                    review_days=rev_days,
                    result_date=res_date_iso,
                    deadline_date=deadline_iso,
                    fits_deadline=fits_dl,
                    is_feasible=is_feas,
                    source_id=lim_id,
                )
            )
        return feas_list

    # Priority 2: Test price stated directly in marketing_requests.question
    if req.question_test_media_per_arm_usd is not None:
        media_arm = float(req.question_test_media_per_arm_usd)
        setup = float(req.question_test_setup_fee_usd or 0.0)
        total_cost = round(2.0 * media_arm + setup, 2)
        fits_budget = avail + 1e-6 >= total_cost
        feas_list.append(
            TestSlotFeasibility(
                slot_name="QuestionPricedTest",
                estimated_cost_usd=total_cost,
                available_for_test_usd=avail,
                fits_budget=fits_budget,
                surplus_or_shortfall_usd=round(avail - total_cost, 2),
                affordable_per_arm_usd=round(max(0.0, (avail - setup) / 2.0), 2),
                deadline_date=deadline_iso,
                is_feasible=fits_budget,
                source_id=req.case_id,
            )
        )
    return feas_list


def select_best_test_slot(slots: list[TestSlotFeasibility]) -> Optional[TestSlotFeasibility]:
    """Select the best slot (choosing the larger feasible sample if multiple fit; else the closest option)."""
    if not slots:
        return None
    feasible = [s for s in slots if s.is_feasible]
    if feasible:
        return max(feasible, key=lambda s: (s.required_per_arm or 0, -s.estimated_cost_usd))
    # None feasible: return the one that fits budget & deadline (or highest sample) to report exact failure reason
    return max(slots, key=lambda s: (int(s.fits_budget), int(s.fits_deadline is True), s.required_per_arm or 0))


def design_proposed_comparison(
    bundle: CaseBundle,
    decision: AllocationDecision,
    ab_analyses: list[CompletedABAnalysis],
    creative_recs: list[CreativeRecommendationItem],
) -> tuple[Optional[ComparisonItem], list[TestSlotFeasibility]]:
    """Build a schema-valid proposed A/B comparison whenever requested or warranted by evidence."""
    req = bundle.request
    ql = req.question.lower()
    slots = compute_test_feasibility(bundle, decision.unallocated_budget_usd)

    has_confounded_ab = any(not a.is_isolating for a in ab_analyses)
    should_propose = bool(
        req.asks_followup_test
        or slots
        or creative_recs
        or "draft creative question" in ql
        or (has_confounded_ab and ("follow-up" in ql or "isolate" in ql or "clean comparison" in ql))
    )
    if not should_propose:
        return None, slots

    # Identify anchor funded placement or top eligible candidate
    anchor_ad_id = (
        decision.allocations[0].ad_variant_id
        if decision.allocations
        else (decision.ranked_eligible[0].ad_id if decision.ranked_eligible else None)
    )
    anchor_scope_id = (
        decision.allocations[0].scope.scope_id
        if decision.allocations
        else (decision.ranked_eligible[0].scope_id if decision.ranked_eligible else None)
    )
    anchor_scope = bundle.scopes.get(anchor_scope_id) if anchor_scope_id else None
    market_label = (
        f"{anchor_scope.region or anchor_scope.country} {anchor_scope.platform} {anchor_scope.channel} audience"
        if anchor_scope
        else "eligible target audience"
    )

    # Derive single isolated change from creative_recs or draft creative question
    m_dq = re.search(r"draft creative question is [\u2018'\u201c\"](.+?)[\u2019'\u201d\"]", req.question, re.I)
    if creative_recs:
        rec = creative_recs[0]
        varied = [rec.element]
        arms = [
            f"Control: current {anchor_ad_id or 'rollout creative'}",
            f"Treatment: {rec.proposed_change[:110]}",
        ]
    elif m_dq:
        varied = [m_dq.group(1).strip()]
        arms = [
            f"Control: current {anchor_ad_id or 'rollout creative'}",
            f"Treatment: single edit testing '{m_dq.group(1).strip()}'",
        ]
    else:
        varied = ["single creative opening or copy cue"]
        arms = [
            f"Control: current {anchor_ad_id or 'rollout creative'}",
            f"Treatment: {anchor_ad_id or 'rollout creative'} with isolated creative edit",
        ]

    held_fixed = [market_label, "offer", "destination", "CTA", "delivery dates", "equal media spend per arm"]
    if anchor_ad_id and anchor_ad_id in bundle.ads:
        ad = bundle.ads[anchor_ad_id]
        if ad.media_type != "text_only" and "video" not in varied[0].lower() and "image" not in varied[0].lower():
            held_fixed.append(f"{ad.media_type} asset")
        if "copy" not in varied[0].lower():
            held_fixed.append("remaining copy")

    obj_phrase = {
        "cost_per_outcome": f"lowers cost per {req.success_event}",
        "net_value": f"increases net value from {req.success_event}",
        "max_confirmed_outcomes": f"increases confirmed {req.success_event} at equal spend",
    }[req.objective]
    op_phrase = "at or below" if req.secondary_operator == "<=" else "at or above"
    decision_rule = (
        f"Randomly split the eligible audience across both arms. Switch to Treatment only if it "
        f"{obj_phrase} AND {req.secondary_metric} stays {op_phrase} {req.secondary_limit_pct:g}% "
        f"after both arms fully settle."
    )

    chosen = select_best_test_slot(slots)
    if chosen is not None and len(slots) > 1:
        # Dual-slot summary appended cleanly into decision_rule
        slot_notes = "; ".join(
            f"{s.slot_name} (${s.estimated_cost_usd:g}, {s.required_per_arm}/{s.available_per_arm} per arm, "
            f"result {s.result_date}, feasible={s.is_feasible})"
            for s in slots
        )
        decision_rule = f"{decision_rule} Slot evaluation: {slot_notes}."

    comp = ComparisonItem(
        status="proposed",
        comparison_id=None,
        arms=arms,
        varied=varied,
        held_fixed=held_fixed,
        decision_rule=decision_rule,
        estimated_cost_usd=chosen.estimated_cost_usd if chosen else None,
        available_for_test_usd=chosen.available_for_test_usd if chosen else None,
        fits_budget=chosen.fits_budget if chosen else None,
        fits_deadline=chosen.fits_deadline if (chosen and chosen.deadline_date) else None,
        sample_size_per_arm=chosen.required_per_arm if chosen else None,
        result_date=chosen.result_date if chosen else None,
    )
    return comp, slots

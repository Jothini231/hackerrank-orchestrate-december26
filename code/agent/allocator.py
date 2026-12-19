"""Deterministic ranking and budget allocator (Phase 2).

Implements Steps 3-6 of Section 8.2 strictly from requirements and data constraints:
  - Excludes all ineligible / non-compliant placements (from `eligibility.py`).
  - Supports three request allocation modes derived directly from the data:
      1. `indivisible_block`: book at most ONE complete signed block at its exact price.
      2. `full_budget_alternative`: book at most ONE full-budget reservation if positive net value.
      3. `standard`: rank compliant placements by objective efficiency per marginal dollar,
         allocate subject to request budget, scope caps, ad caps, capacity caps, and
         active shared ad caps, recomputing remaining headroom after every allocation.
  - Leaves unsupported spend unallocated (`unallocated_budget_usd` excludes test costs).
  - Asserts all hard budget & cap invariants before returning.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Optional

from agent.eligibility import EvaluatedCandidate, evaluate_candidates
from agent.schemas import AllocationItem, CaseBundle, ScopeRef


MIN_ALLOCATION_USD = 1.00


@dataclass
class AllocationDecision:
    """Complete deterministic allocation outcome for one case_id."""

    case_id: str
    mode: str  # "indivisible_block" | "full_budget_alternative" | "standard"
    allocations: list[AllocationItem]
    unallocated_budget_usd: float
    candidates: list[EvaluatedCandidate]
    ranked_eligible: list[EvaluatedCandidate]
    unallocated_reasons: list[str] = field(default_factory=list)


def _secondary_safety_margin(cand: EvaluatedCandidate) -> Fraction:
    """Exact distance inside the secondary limit (higher is safer)."""
    sec = cand.metrics.secondary
    lim = Fraction(str(sec.limit_pct))
    if sec.compliance_basis == "worst_case_cohort_bound" and sec.worst_case_pct is not None:
        val = Fraction(str(sec.worst_case_pct))
    elif sec.metric.numerator is not None and sec.metric.denominator:
        val = Fraction(sec.metric.numerator * 100, sec.metric.denominator)
    else:
        return Fraction(0)
    return (lim - val) if sec.operator == "<=" else (val - lim)


def _primary_efficiency_fraction(cand: EvaluatedCandidate, objective: str) -> Fraction:
    """Exact marginal-dollar efficiency score (higher is ALWAYS better).

    - `cost_per_outcome`: `outcomes / spend_usd` (inverse of CPO -> lower CPO ranks first).
    - `max_confirmed_outcomes`: `outcomes / spend_usd` (maximizes expected confirmed outcomes
      per dollar of budget; identical to raw outcomes when historical spend is equal).
    - `net_value`: `(outcomes * net_unit_contrib - spend_usd) / spend_usd` (net contribution
      per dollar of ad spend -> optimal fractional-knapsack priority).
    """
    pm = cand.metrics
    spend = Fraction(str(pm.spend_usd))
    outcomes = pm.qualifying_outcomes or 0
    if spend <= 0 or outcomes <= 0:
        return Fraction(-10**9)
    if objective in ("cost_per_outcome", "max_confirmed_outcomes"):
        return Fraction(outcomes) / spend
    if objective == "net_value":
        if pm.primary.value is None:
            return Fraction(-10**9)
        return Fraction(str(pm.primary.value)) / spend
    raise ValueError(f"Unsupported objective: {objective}")


def _rank_candidates(
    eligible: list[EvaluatedCandidate],
    bundle: CaseBundle,
    mode: str,
) -> list[EvaluatedCandidate]:
    """Deterministically rank eligible, compliant candidates for the case's objective & mode."""
    obj = bundle.request.objective

    if mode == "indivisible_block":
        # Rank by projected block outcomes DESC, lower block price ASC, safer secondary margin DESC,
        # higher historical outcomes DESC, then deterministic (scope_id, ad_id).
        return sorted(
            eligible,
            key=lambda c: (
                -(c.metrics.projected_outcomes or 0),
                c.metrics.reservation_price_usd or 1e9,
                -_secondary_safety_margin(c),
                -(c.metrics.qualifying_outcomes or 0),
                c.scope_id,
                c.ad_id,
            ),
        )

    if mode == "full_budget_alternative":
        # Rank by projected net value DESC, safer secondary margin DESC, projected outcomes DESC,
        # then deterministic (scope_id, ad_id).
        return sorted(
            eligible,
            key=lambda c: (
                -(c.metrics.projected_net_value_usd or -1e9),
                -_secondary_safety_margin(c),
                -(c.metrics.projected_outcomes or 0),
                c.scope_id,
                c.ad_id,
            ),
        )

    # Standard mode: marginal-dollar efficiency DESC, secondary margin DESC,
    # historical qualifying outcomes DESC, deterministic (scope_id, ad_id).
    return sorted(
        eligible,
        key=lambda c: (
            -_primary_efficiency_fraction(c, obj),
            -_secondary_safety_margin(c),
            -(c.metrics.qualifying_outcomes or 0),
            c.scope_id,
            c.ad_id,
        ),
    )


def allocate_budget(
    bundle: CaseBundle,
    creative_eligibility: Optional[dict[tuple[str, str], tuple[bool, str]]] = None,
    min_allocation_usd: float = MIN_ALLOCATION_USD,
    one_winner_per_scope: bool = False,
) -> AllocationDecision:
    """Compute the deterministic budget allocation plan for one CaseBundle.

    Parameters
    ----------
    bundle:
        Cutoff-enforced `CaseBundle`.
    creative_eligibility:
        Optional Phase 3 creative clearance overrides `(scope_id, ad_id) -> (ok, reason)`.
    min_allocation_usd:
        Minimum spend threshold ($1.00 default); smaller dust remainders stay unallocated.
    one_winner_per_scope:
        Defaults to False: when the best ad in a scope hits an ad-specific cap below the
        scope cap (e.g., SKU stock limit), remaining eligible scope headroom can fund the
        next-best compliant ad in that scope (global greedy fractional-knapsack).
    """
    req = bundle.request
    budget = round(float(req.budget_usd), 2)
    candidates = evaluate_candidates(bundle, creative_eligibility=creative_eligibility)
    eligible = [c for c in candidates if c.is_eligible]

    if req.is_indivisible_block:
        mode = "indivisible_block"
    elif req.is_full_budget_alternative:
        mode = "full_budget_alternative"
    else:
        mode = "standard"

    ranked = _rank_candidates(eligible, bundle, mode)
    allocations: list[AllocationItem] = []
    remaining_budget = budget
    unalloc_reasons: list[str] = []

    if not ranked:
        unalloc_reasons.append("No eligible placement has settled secondary compliance and valid primary metrics.")
        return _finalize_and_verify(bundle, mode, allocations, remaining_budget, candidates, ranked, unalloc_reasons)

    # --- Mode 1: Indivisible full block (book at most ONE complete block) ---
    if mode == "indivisible_block":
        for cand in ranked:
            price = cand.metrics.reservation_price_usd
            if price is None or price <= 0:
                continue
            if price <= remaining_budget + 1e-6 and price <= cand.scope_cap_usd + 1e-6:
                alloc_amt = round(price, 2)
                allocations.append(
                    AllocationItem(
                        ad_variant_id=cand.ad_id,
                        scope=ScopeRef(scope_id=cand.scope_id),
                        allocation_usd=alloc_amt,
                    )
                )
                remaining_budget = round(remaining_budget - alloc_amt, 2)
                if remaining_budget > 0:
                    unalloc_reasons.append(
                        f"Request restricts booking to at most one complete indivisible block (${alloc_amt:.2f}); "
                        f"remaining ${remaining_budget:.2f} left unallocated."
                    )
                break
        if not allocations:
            unalloc_reasons.append("No compliant indivisible block fits within the remaining budget and scope cap.")
        return _finalize_and_verify(bundle, mode, allocations, remaining_budget, candidates, ranked, unalloc_reasons)

    # --- Mode 2: Full-budget reservation alternative (book at most ONE if positive net value) ---
    if mode == "full_budget_alternative":
        for cand in ranked:
            price = cand.metrics.reservation_price_usd
            nv = cand.metrics.projected_net_value_usd
            if price is None or price <= 0 or nv is None or nv <= 0:
                continue
            if price <= remaining_budget + 1e-6 and price <= cand.scope_cap_usd + 1e-6:
                alloc_amt = round(price, 2)
                allocations.append(
                    AllocationItem(
                        ad_variant_id=cand.ad_id,
                        scope=ScopeRef(scope_id=cand.scope_id),
                        allocation_usd=alloc_amt,
                    )
                )
                remaining_budget = round(remaining_budget - alloc_amt, 2)
                if remaining_budget > 0:
                    unalloc_reasons.append(
                        f"Full-budget alternative booked at ${alloc_amt:.2f}; remaining ${remaining_budget:.2f} unallocated."
                    )
                break
        if not allocations:
            unalloc_reasons.append("No compliant full-budget alternative delivers positive projected net value.")
        return _finalize_and_verify(bundle, mode, allocations, remaining_budget, candidates, ranked, unalloc_reasons)

    # --- Mode 3: Standard greedy allocation with scope caps, ad caps, capacity caps & shared caps ---
    remaining_scope_cap: dict[str, float] = {}
    for sid, sc in bundle.scopes.items():
        if sc.eligible is True:
            remaining_scope_cap[sid] = budget if sc.max_spend_usd is None else min(budget, float(sc.max_spend_usd))
        else:
            remaining_scope_cap[sid] = 0.0

    # Active shared caps (list of {"ad_ids": [...], "cap_usd": float})
    shared_cap_remaining: list[tuple[set[str], float]] = [
        (set(sc["ad_ids"]), float(sc["cap_usd"])) for sc in req.active_shared_caps
    ]
    funded_scopes: set[str] = set()

    for cand in ranked:
        if remaining_budget < min_allocation_usd:
            break
        if one_winner_per_scope and cand.scope_id in funded_scopes:
            continue

        sc_rem = remaining_scope_cap.get(cand.scope_id, 0.0)
        headroom = min(remaining_budget, sc_rem, cand.effective_headroom_usd)

        # Enforce any active shared ad cap covering this ad_id
        for ad_set, sh_rem in shared_cap_remaining:
            if cand.ad_id in ad_set:
                headroom = min(headroom, sh_rem)

        alloc_amt = round(max(0.0, headroom), 2)
        if alloc_amt < min_allocation_usd:
            continue

        allocations.append(
            AllocationItem(
                ad_variant_id=cand.ad_id,
                scope=ScopeRef(scope_id=cand.scope_id),
                allocation_usd=alloc_amt,
            )
        )
        funded_scopes.add(cand.scope_id)
        remaining_budget = round(remaining_budget - alloc_amt, 2)
        remaining_scope_cap[cand.scope_id] = round(sc_rem - alloc_amt, 2)
        for idx, (ad_set, sh_rem) in enumerate(shared_cap_remaining):
            if cand.ad_id in ad_set:
                shared_cap_remaining[idx] = (ad_set, round(sh_rem - alloc_amt, 2))

    if remaining_budget > 0:
        if remaining_budget < min_allocation_usd and any(remaining_scope_cap.get(c.scope_id, 0) > 0 for c in ranked):
            unalloc_reasons.append(
                f"Remaining ${remaining_budget:.2f} is below minimum allocation threshold (${min_allocation_usd:.2f})."
            )
        else:
            unalloc_reasons.append(
                f"Remaining ${remaining_budget:.2f} left unallocated after funding all eligible compliant placements up to active caps."
            )

    return _finalize_and_verify(bundle, mode, allocations, remaining_budget, candidates, ranked, unalloc_reasons)


def _finalize_and_verify(
    bundle: CaseBundle,
    mode: str,
    allocations: list[AllocationItem],
    remaining_budget: float,
    candidates: list[EvaluatedCandidate],
    ranked: list[EvaluatedCandidate],
    unalloc_reasons: list[str],
) -> AllocationDecision:
    """Assert all hard constraints before returning (Section 8.4 & Hard Rule 4.6)."""
    budget = round(float(bundle.request.budget_usd), 2)
    total_alloc = round(sum(a.allocation_usd for a in allocations), 2)
    unalloc = round(budget - total_alloc, 2)

    assert abs((total_alloc + unalloc) - budget) <= 1e-6, (
        f"Budget reconciliation failed for {bundle.request.case_id}: {total_alloc} + {unalloc} != {budget}"
    )
    assert unalloc >= -1e-6, f"Negative unallocated budget for {bundle.request.case_id}: {unalloc}"
    if abs(unalloc) < 1e-6:
        unalloc = 0.0

    cand_map = {(c.scope_id, c.ad_id): c for c in candidates}
    scope_totals: dict[str, float] = {}
    for a in allocations:
        key = (a.scope.scope_id, a.ad_variant_id)
        cand = cand_map[key]
        assert cand.is_eligible, f"Funded ineligible placement {key} in {bundle.request.case_id}"
        assert a.allocation_usd <= cand.effective_headroom_usd + 1e-6, (
            f"Allocation {a.allocation_usd} exceeds headroom {cand.effective_headroom_usd} for {key}"
        )
        scope_totals[a.scope.scope_id] = scope_totals.get(a.scope.scope_id, 0.0) + a.allocation_usd

    for sid, stot in scope_totals.items():
        sc = bundle.scopes[sid]
        assert sc.eligible is True, f"Funded ineligible scope {sid}"
        if sc.max_spend_usd is not None:
            assert stot <= sc.max_spend_usd + 1e-6, f"Scope cap breached on {sid}: {stot} > {sc.max_spend_usd}"

    for sh in bundle.request.active_shared_caps:
        ad_set = set(sh["ad_ids"])
        sh_tot = sum(a.allocation_usd for a in allocations if a.ad_variant_id in ad_set)
        assert sh_tot <= float(sh["cap_usd"]) + 1e-6, (
            f"Shared cap breached for {ad_set}: {sh_tot} > {sh['cap_usd']}"
        )

    return AllocationDecision(
        case_id=bundle.request.case_id,
        mode=mode,
        allocations=allocations,
        unallocated_budget_usd=unalloc,
        candidates=candidates,
        ranked_eligible=ranked,
        unallocated_reasons=unalloc_reasons,
    )

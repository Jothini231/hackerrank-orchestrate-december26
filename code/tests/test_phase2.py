"""Phase 2 tests: deterministic eligibility, ranking, caps, shared caps, block modes, and sample calibration."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from agent.allocator import allocate_budget
from agent.data import DataStore
from agent.eligibility import evaluate_candidates
from agent.schemas import (
    AdLimitSnapshot,
    AdRecord,
    CampaignBrief,
    CaseBundle,
    DeliveryRecord,
    OutcomeSnapshot,
    RequestRecord,
    ScopeRecord,
    SecondarySnapshot,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CLEANED_DB = REPO_ROOT / "code" / "cleaned" / "cleaned.sqlite"


@pytest.fixture(scope="module")
def store() -> DataStore:
    assert CLEANED_DB.is_file(), "Run code/agent/cleaning.py before Phase 2 tests."
    return DataStore(CLEANED_DB)


def _mini_bundle(
    *,
    budget: float = 100.0,
    scope_cap: float | None = 80.0,
    ad_cap: float | None = None,
    rem_cap: int | None = None,
    sec_num: int | None = 2,
    sec_den: int = 50,
    sec_window: int = 3,
    sec_rep: str = "2026-06-05",
    sec_settles: str | None = None,
    objective: str = "cost_per_outcome",
    outcomes: int = 10,
    spend: float = 50.0,
) -> CaseBundle:
    req = RequestRecord(
        case_id="c_test",
        campaign_id="campaign_01",
        split="scored",
        question="Q",
        as_of="2026-06-05",
        decision_deadline="2026-06-07",
        budget_usd=budget,
        objective=objective,  # type: ignore[arg-type]
        success_event="ord",
        outcome_value_usd=20.0 if objective == "net_value" else None,
        secondary_metric="ret",
        secondary_operator="<=",
        secondary_limit_pct=10.0,
    )
    brief = CampaignBrief(
        campaign_id="campaign_01",
        brief_file="t.md",
        title="T",
        about="T",
        primary_metric_text="CPO",
        qualifying_outcome_text="Order",
        decision_deadline_text="2d",
        raw_markdown="# T",
    )
    sc = ScopeRecord(
        scope_id="s1",
        case_id="c_test",
        scope_type="client",
        country="US",
        region="NY",
        audience="all",
        platform="Facebook",
        channel="facebook_feed",
        eligible=True,
        max_spend_usd=scope_cap,
    )
    ad = AdRecord(
        ad_id="ad_1",
        campaign_id="campaign_01",
        ad_copy="Buy now",
        ad_copy_language="en",
        media_paths=[],
        media_type="text_only",
        all_media_exist_on_disk=True,
        ad_source="campaign",
        brand="B",
    )
    deliv = DeliveryRecord(
        delivery_id="d1",
        scope_id="s1",
        ad_id="ad_1",
        case_id="c_test",
        campaign_id="campaign_01",
        ad_source="campaign",
        delivery_date="2026-06-01",
        impressions=1000,
        clicks=50,
        spend_usd=spend,
    )
    out = OutcomeSnapshot(
        report_id="o1",
        delivery_id="d1",
        event="ord",
        stage="outcome",
        count=outcomes,
        reported_on="2026-06-03",
    )
    sec = SecondarySnapshot(
        report_id="sr1",
        delivery_id="d1",
        metric="ret",
        numerator=sec_num,
        denominator=sec_den,
        window_days=sec_window,
        reported_on=sec_rep,
        settles_on=sec_settles,
        delivery_date="2026-06-01",
        days_since_delivery=4,
    )
    lims = {}
    if ad_cap is not None or rem_cap is not None:
        lims[("s1", "ad_1")] = AdLimitSnapshot(
            limit_id="l1",
            scope_id="s1",
            ad_id="ad_1",
            max_spend_usd=ad_cap,
            remaining_capacity=rem_cap,
            effective_on="2026-06-05",
            reported_on="2026-06-05",
            reason="Limit",
            limit_type="active_candidate",
        )
    return CaseBundle(
        request=req,
        brief=brief,
        scopes={"s1": sc},
        ads={"ad_1": ad},
        deliveries={"d1": deliv},
        latest_outcomes={"d1": out},
        latest_secondaries={"d1": sec},
        active_ad_limits=lims,
    )


# ---------------------------------------------------------------------------
# Pure unit tests (Section 11 minimum requirements)
# ---------------------------------------------------------------------------


def test_budget_below_minimum_allocation_left_unallocated():
    b = _mini_bundle(budget=0.50, scope_cap=10.0)
    dec = allocate_budget(b, min_allocation_usd=1.00)
    assert dec.allocations == []
    assert dec.unallocated_budget_usd == 0.50


def test_scope_cap_and_ad_limit_clamped():
    # Scope cap 60 < budget 100
    b1 = _mini_bundle(budget=100.0, scope_cap=60.0)
    d1 = allocate_budget(b1)
    assert d1.allocations[0].allocation_usd == 60.0
    assert d1.unallocated_budget_usd == 40.0

    # Ad limit 35 < scope cap 60
    b2 = _mini_bundle(budget=100.0, scope_cap=60.0, ad_cap=35.0)
    d2 = allocate_budget(b2)
    assert d2.allocations[0].allocation_usd == 35.0
    assert d2.unallocated_budget_usd == 65.0

    # Positive remaining_capacity = 4 units * ($50 / 10 = $5 CPO) = $20 < ad_cap $35
    b3 = _mini_bundle(budget=100.0, scope_cap=60.0, ad_cap=35.0, rem_cap=4)
    d3 = allocate_budget(b3)
    assert d3.allocations[0].allocation_usd == 20.0
    assert d3.unallocated_budget_usd == 80.0

    # Zero remaining_capacity blocks funding completely
    b4 = _mini_bundle(budget=100.0, scope_cap=60.0, ad_cap=35.0, rem_cap=0)
    d4 = allocate_budget(b4)
    assert d4.allocations == []
    assert d4.unallocated_budget_usd == 100.0


def test_immature_or_pending_secondary_not_funded():
    # Immature partial window (reported 2026-06-02 -> 1 day < 3 window_days)
    b_imm = _mini_bundle(sec_num=1, sec_den=50, sec_window=3, sec_rep="2026-06-02")
    d_imm = allocate_budget(b_imm)
    assert d_imm.allocations == []
    assert d_imm.unallocated_budget_usd == 100.0

    # Pending (numerator=None)
    b_pend = _mini_bundle(sec_num=None, sec_den=50, sec_window=3, sec_rep="2026-06-05", sec_settles="2026-06-08")
    d_pend = allocate_budget(b_pend)
    assert d_pend.allocations == []
    assert d_pend.unallocated_budget_usd == 100.0


def test_creative_eligibility_override_hook_blocks_non_cleared_ad():
    b = _mini_bundle(budget=100.0, scope_cap=100.0)
    dec = allocate_budget(b, creative_eligibility={("s1", "ad_1"): (False, "Missing required CTA")})
    assert dec.allocations == []
    assert dec.unallocated_budget_usd == 100.0
    assert any("creative_clearance_failed" in r for r in dec.candidates[0].exclusion_reasons)


# ---------------------------------------------------------------------------
# Real-dataset integration tests
# ---------------------------------------------------------------------------


def test_shared_cap_enforced_case_82(store: DataStore):
    b = store.get_case_bundle("case_82")
    dec = allocate_budget(b)
    # Active shared cap for ad_135 + ad_136 = $110 (effective 2026-10-05)
    # ad_135 gets $72 (ad limit), ad_136 clamped to $110 - $72 = $38 (not $53), unallocated = $15
    alloc_map = {(a.scope.scope_id, a.ad_variant_id): a.allocation_usd for a in dec.allocations}
    assert alloc_map == {("scope_1381", "ad_135"): 72.0, ("scope_1382", "ad_136"): 38.0}
    assert dec.unallocated_budget_usd == 15.0


def test_indivisible_block_books_single_complete_block_case_54(store: DataStore):
    b = store.get_case_bundle("case_54")
    dec = allocate_budget(b)
    assert dec.mode == "indivisible_block"
    assert len(dec.allocations) == 1
    assert dec.allocations[0].ad_variant_id == "ad_41"
    assert dec.allocations[0].allocation_usd == 150.0
    assert dec.unallocated_budget_usd == 10.0


def test_full_budget_alternative_positive_case_59_and_negative_case_470(store: DataStore):
    # case_59: ad_102 has higher projected net value than ad_101? Check positive single booking
    b59 = store.get_case_bundle("case_59")
    d59 = allocate_budget(b59)
    assert d59.mode == "full_budget_alternative"
    assert len(d59.allocations) == 1
    assert d59.allocations[0].allocation_usd == 135.0
    assert d59.unallocated_budget_usd == 0.0

    # case_470: both alternatives have negative net value -> $0 allocated, $135 unallocated
    b470 = store.get_case_bundle("case_470")
    d470 = allocate_budget(b470)
    assert d470.mode == "full_budget_alternative"
    assert d470.allocations == []
    assert d470.unallocated_budget_usd == 135.0


def test_zero_compliant_case_429_and_uncertainty_case_642_643(store: DataStore):
    b429 = store.get_case_bundle("case_429")
    d429 = allocate_budget(b429)
    assert d429.allocations == []
    assert d429.unallocated_budget_usd == 140.0

    # case_642: Spanish ad_191 worst-case 2.0% <= 2% -> eligible!
    b642 = store.get_case_bundle("case_642")
    cands642 = {c.ad_id: c for c in evaluate_candidates(b642) if c.scope_id == "scope_1462"}
    assert cands642["ad_191"].is_eligible is True

    # case_643: Spanish ad_191 worst-case 3.0% > 2% -> excluded!
    b643 = store.get_case_bundle("case_643")
    cands643 = {c.ad_id: c for c in evaluate_candidates(b643) if c.scope_id == "scope_1464"}
    assert cands643["ad_191"].is_eligible is False


def test_all_500_scored_cases_satisfy_hard_invariants(store: DataStore):
    scored = store.list_case_ids("scored")
    assert len(scored) == 500
    for cid in scored:
        b = store.get_case_bundle(cid)
        dec = allocate_budget(b)
        # _finalize_and_verify already asserts all budget, scope, ad, shared-cap, and compliance invariants
        assert round(sum(a.allocation_usd for a in dec.allocations) + dec.unallocated_budget_usd, 2) == round(
            b.request.budget_usd, 2
        )


def test_all_37_samples_calibration_matches_reference(store: DataStore):
    souts = {
        r["case_id"]: r
        for r in csv.DictReader(open(REPO_ROOT / "dataset" / "sample_output.csv", encoding="utf-8"))
    }
    for cid in store.list_case_ids("sample"):
        b = store.get_case_bundle(cid)
        dec = allocate_budget(b)
        ours = sorted((a.scope.scope_id, a.ad_variant_id, round(a.allocation_usd, 2)) for a in dec.allocations)
        ref = sorted(
            (x["scope"]["scope_id"], x["ad_variant_id"], round(float(x["allocation_usd"]), 2))
            for x in json.loads(souts[cid]["allocations_json"])
        )
        assert ours == ref, f"Allocation mismatch on {cid}: ours={ours} vs ref={ref}"
        assert round(dec.unallocated_budget_usd, 2) == round(float(souts[cid]["unallocated_budget_usd"]), 2)

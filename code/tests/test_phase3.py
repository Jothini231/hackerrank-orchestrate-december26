"""Phase 3 tests: creative clearance, video anchoring, completed A/B, peer comparability, and test feasibility."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.allocator import allocate_budget
from agent.creative import (
    analyze_video_delivery,
    build_creative_recommendations,
    evaluate_creative_clearance,
    format_ms_range,
)
from agent.data import DataStore
from agent.experiments import (
    analyze_completed_ab_tests,
    compute_test_feasibility,
    design_proposed_comparison,
    evaluate_peer_benchmarks,
    select_best_test_slot,
)
from agent.schemas import (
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
    assert CLEANED_DB.is_file(), "Run code/agent/cleaning.py before Phase 3 tests."
    return DataStore(CLEANED_DB)


# ---------------------------------------------------------------------------
# Creative clearance, video anchoring, and missing-asset non-fabrication
# ---------------------------------------------------------------------------


def test_deterministic_creative_clearance_gates(store: DataStore):
    # case_103: Ramp requires CTA 'Request a demo' -> disqualifies ad_54 ('Learn More'), keeps ad_55 ($108)
    b103 = store.get_case_bundle("case_103")
    ov103, _, _ = evaluate_creative_clearance(b103)
    assert ov103[("scope_1115", "ad_54")][0] is False
    d103 = allocate_budget(b103, creative_eligibility=ov103)
    assert [(a.ad_variant_id, a.allocation_usd) for a in d103.allocations] == [("ad_55", 108.0)]
    assert d103.unallocated_budget_usd == 22.0

    # case_188: DailyObjects requires single image -> disqualifies 8-image carousel ad_33, keeps ad_34 ($118)
    b188 = store.get_case_bundle("case_188")
    ov188, _, _ = evaluate_creative_clearance(b188)
    assert ov188[("scope_1156", "ad_33")][0] is False
    d188 = allocate_budget(b188, creative_eligibility=ov188)
    assert [(a.ad_variant_id, a.allocation_usd) for a in d188.allocations] == [("ad_34", 118.0)]

    # case_570 (caption-only) vs case_236 (mobile video)
    b570 = store.get_case_bundle("case_570")
    ov570, _, _ = evaluate_creative_clearance(b570)
    assert ov570[("scope_1335", "ad_13")][0] is False
    assert allocate_budget(b570, creative_eligibility=ov570).allocations[0].ad_variant_id == "ad_12"

    b236 = store.get_case_bundle("case_236")
    ov236, _, _ = evaluate_creative_clearance(b236)
    assert ov236[("scope_1179", "ad_12")][0] is False
    assert allocate_budget(b236, creative_eligibility=ov236).allocations[0].ad_variant_id == "ad_13"

    # case_455 (Telugu copy) vs case_388 (English copy)
    b455 = store.get_case_bundle("case_455")
    ov455, _, _ = evaluate_creative_clearance(b455)
    assert allocate_budget(b455, creative_eligibility=ov455).allocations[0].ad_variant_id == "ad_217"

    b388 = store.get_case_bundle("case_388")
    ov388, _, _ = evaluate_creative_clearance(b388)
    assert allocate_budget(b388, creative_eligibility=ov388).allocations[0].ad_variant_id == "ad_216"

    # case_249 (max 4s video slot -> ad_192 0..3.9s) vs case_394 (full-length -> ad_193 0..10.0s)
    b249 = store.get_case_bundle("case_249")
    ov249, _, _ = evaluate_creative_clearance(b249)
    assert allocate_budget(b249, creative_eligibility=ov249).allocations[0].ad_variant_id == "ad_192"

    b394 = store.get_case_bundle("case_394")
    ov394, _, _ = evaluate_creative_clearance(b394)
    assert allocate_budget(b394, creative_eligibility=ov394).allocations[0].ad_variant_id == "ad_193"

    # case_579 (finserv PDF -> ad_210) vs case_241 (general PDF -> ad_211)
    b579 = store.get_case_bundle("case_579")
    ov579, _, _ = evaluate_creative_clearance(b579)
    assert allocate_budget(b579, creative_eligibility=ov579).allocations[0].ad_variant_id == "ad_210"

    b241 = store.get_case_bundle("case_241")
    ov241, _, _ = evaluate_creative_clearance(b241)
    assert allocate_budget(b241, creative_eligibility=ov241).allocations[0].ad_variant_id == "ad_211"

    # case_64 (views-without-conversions -> ad_132)
    b64 = store.get_case_bundle("case_64")
    ov64, _, _ = evaluate_creative_clearance(b64)
    assert allocate_budget(b64, creative_eligibility=ov64).allocations[0].ad_variant_id == "ad_132"


def test_visual_clearance_emits_tasks_without_fabricating_in_no_llm_mode(store: DataStore):
    b126 = store.get_case_bundle("case_126")
    _, audits, tasks = evaluate_creative_clearance(b126)
    assert len(tasks) == 2
    windows = {t.ad_id: (t.window_start_ms, t.window_end_ms) for t in tasks}
    assert windows == {"ad_198": (6300, 11500), "ad_199": (0, 5200)}
    assert all(a.basis == "visual_pending_no_llm" for a in audits)


def test_missing_creative_asset_no_invented_details():
    req = RequestRecord(
        case_id="c_miss",
        campaign_id="campaign_01",
        split="scored",
        question="Draft a new creative brief for this campaign.",
        as_of="2026-06-05",
        decision_deadline="2026-06-07",
        budget_usd=100.0,
        objective="cost_per_outcome",
        success_event="ord",
        secondary_metric="ret",
        secondary_operator="<=",
        secondary_limit_pct=10.0,
        asks_creative_brief=True,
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
        case_id="c_miss",
        scope_type="client",
        country="US",
        region="NY",
        audience="all",
        platform="Facebook",
        channel="facebook_feed",
        eligible=True,
        max_spend_usd=100.0,
    )
    ad = AdRecord(
        ad_id="ad_m",
        campaign_id="campaign_01",
        ad_copy="Verified headline line.",
        ad_copy_language="en",
        cta_raw="Shop Now",
        cta_norm="shop now",
        media_paths=["media/missing_asset.jpg"],
        media_type="single_image",
        all_media_exist_on_disk=False,
        ad_source="campaign",
        brand="B",
    )
    deliv = DeliveryRecord(
        delivery_id="d1",
        scope_id="s1",
        ad_id="ad_m",
        case_id="c_miss",
        campaign_id="campaign_01",
        ad_source="campaign",
        delivery_date="2026-06-01",
        impressions=1000,
        clicks=50,
        spend_usd=50.0,
    )
    b = CaseBundle(
        request=req,
        brief=brief,
        scopes={"s1": sc},
        ads={"ad_m": ad},
        deliveries={"d1": deliv},
        latest_outcomes={"d1": OutcomeSnapshot(report_id="o1", delivery_id="d1", event="ord", stage="outcome", count=10, reported_on="2026-06-03")},
        latest_secondaries={"d1": SecondarySnapshot(report_id="sr1", delivery_id="d1", metric="ret", numerator=1, denominator=50, window_days=3, reported_on="2026-06-05", delivery_date="2026-06-01", days_since_delivery=4)},
    )
    recs = build_creative_recommendations(b, ["ad_m"], [], [])
    assert len(recs) == 1
    assert "asset unavailable" in recs[0].proposed_change.lower()
    assert "missing_asset.jpg" not in recs[0].proposed_change


def test_video_segment_anchoring_case_01_and_case_34(store: DataStore):
    b01 = store.get_case_bundle("case_01")
    v03 = analyze_video_delivery(b01, "delivery_03")
    assert v03 is not None
    assert v03.best_later_label == "00:03\u201300:04"
    assert v03.best_later_segment_id == "video-segment_02"
    assert v03.best_later_cta_per_100 is not None and v03.opening_cta_per_100 is not None
    assert v03.best_later_cta_per_100 > v03.opening_cta_per_100

    b34 = store.get_case_bundle("case_34")
    did34 = next(iter(b34.video_segments.keys()))
    v34 = analyze_video_delivery(b34, did34)
    assert v34 is not None
    assert v34.best_later_label == "00:04\u201300:07.8"
    assert format_ms_range(6300, 11500) == "00:06.3\u201300:11.5"


# ---------------------------------------------------------------------------
# Completed A/B tests, peer comparability, and proposed test feasibility
# ---------------------------------------------------------------------------


def test_completed_ab_attribution_pooling_and_language(store: DataStore):
    # Isolated (case_01 ab-test_01)
    ab01 = analyze_completed_ab_tests(store.get_case_bundle("case_01"))
    assert len(ab01) == 1
    assert ab01[0].is_isolating is True
    assert "Clean isolated comparison" in ab01[0].finding

    # Confounded copy+CTA (case_112) -> NOT isolating
    ab112 = analyze_completed_ab_tests(store.get_case_bundle("case_112"))
    assert ab112[0].is_isolating is False
    assert "NOT element-isolating" in ab112[0].finding

    # Poolable multi-delivery (case_412) -> pooled
    ab412 = analyze_completed_ab_tests(store.get_case_bundle("case_412"))
    assert ab412[0].poolability == "poolable"
    assert ab412[0].arm_02_metrics is not None
    assert "pooled across reconciled deliveries" in ab412[0].finding

    # Non-poolable multi-delivery (case_52) -> NOT pooled
    ab52 = analyze_completed_ab_tests(store.get_case_bundle("case_52"))
    assert ab52[0].poolability == "non_poolable"
    assert ab52[0].arm_02_metrics is None
    assert "NOT pooled" in ab52[0].finding

    # Language comparison (case_638) -> cites BOTH copy language and audience language
    ab638 = analyze_completed_ab_tests(store.get_case_bundle("case_638"))
    assert "en->mr" in ab638[0].finding
    assert "mr-IN" in ab638[0].finding


def test_peer_benchmark_comparability(store: DataStore):
    # case_01 (Starbucks Boston): Dunkin' Boston peer has matching goal, market, and 7d window -> comparable!
    peers01 = evaluate_peer_benchmarks(store.get_case_bundle("case_01"))
    dunkin_boston = [p for p in peers01 if p.delivery_id == "delivery_724"]
    assert len(dunkin_boston) == 1
    assert dunkin_boston[0].is_comparable_benchmark is True

    # case_03 (Target): Best Buy Garmin peer has different outcome event & secondary metric -> NOT comparable!
    peers03 = evaluate_peer_benchmarks(store.get_case_bundle("case_03"))
    assert len(peers03) >= 1
    assert all(not p.is_comparable_benchmark for p in peers03)


def test_proposed_test_feasibility_cost_capacity_and_deadlines(store: DataStore):
    # case_50 (IKEA): start Jan 28 + ceil(15/18)=1d + 2d review = Jan 31 <= Jan 31 (fits_deadline=True), cost=$50
    b50 = store.get_case_bundle("case_50")
    d50 = allocate_budget(b50)
    slots50 = compute_test_feasibility(b50, d50.unallocated_budget_usd)
    assert len(slots50) == 1
    assert slots50[0].estimated_cost_usd == 50.0
    assert slots50[0].result_date == "2026-01-31"
    assert slots50[0].fits_deadline is True
    assert slots50[0].fits_capacity is True

    # case_138 (Cadbury, starts Dec 10 -> result Dec 13 <= Dec 13) vs case_426 (starts Dec 11 -> result Dec 14 > Dec 13)
    b138 = store.get_case_bundle("case_138")
    s138 = compute_test_feasibility(b138, allocate_budget(b138).unallocated_budget_usd)[0]
    assert s138.estimated_cost_usd == 46.0
    assert s138.result_date == "2026-12-13"
    assert s138.fits_deadline is True

    b426 = store.get_case_bundle("case_426")
    s426 = compute_test_feasibility(b426, allocate_budget(b426).unallocated_budget_usd)[0]
    assert s426.result_date == "2026-12-14"
    assert s426.fits_deadline is False

    # case_433 (Postman dual slot: Standard misses Feb 25; Accelerated 17>=16 & Feb 25 <= Feb 25 -> FEASIBLE)
    b433 = store.get_case_bundle("case_433")
    slots433 = {s.slot_name: s for s in compute_test_feasibility(b433, allocate_budget(b433).unallocated_budget_usd)}
    assert slots433["Standard"].result_date == "2026-02-26" and slots433["Standard"].fits_deadline is False
    assert slots433["Accelerated"].result_date == "2026-02-25" and slots433["Accelerated"].is_feasible is True
    assert select_best_test_slot(list(slots433.values())).slot_name == "Accelerated"

    # case_459 (Postman dual slot: Standard misses Feb 25; Accelerated has only 13<16 -> NEITHER FEASIBLE)
    b459 = store.get_case_bundle("case_459")
    slots459 = {s.slot_name: s for s in compute_test_feasibility(b459, allocate_budget(b459).unallocated_budget_usd)}
    assert slots459["Standard"].fits_deadline is False
    assert slots459["Accelerated"].fits_capacity is False
    assert all(not s.is_feasible for s in slots459.values())

    # case_636 (available=$60 >= $50 -> fits_budget=True) vs case_637 (available=$30 < $50 -> fits_budget=False)
    b636 = store.get_case_bundle("case_636")
    d636 = allocate_budget(b636)
    comp636, _ = design_proposed_comparison(b636, d636, [], [])
    assert comp636 is not None
    assert comp636.estimated_cost_usd == 50.0
    assert comp636.available_for_test_usd == 60.0
    assert comp636.fits_budget is True

    b637 = store.get_case_bundle("case_637")
    d637 = allocate_budget(b637)
    comp637, _ = design_proposed_comparison(b637, d637, [], [])
    assert comp637 is not None
    assert comp637.estimated_cost_usd == 50.0
    assert comp637.available_for_test_usd == 30.0
    assert comp637.fits_budget is False

    # case_121 (media $27/arm + $6 setup fee = $60)
    b121 = store.get_case_bundle("case_121")
    s121 = compute_test_feasibility(b121, allocate_budget(b121).unallocated_budget_usd)[0]
    assert s121.estimated_cost_usd == 60.0


def test_phase3_pipeline_runs_cleanly_across_all_500_scored_cases(store: DataStore):
    scored = store.list_case_ids("scored")
    visual_task_cases = 0
    det_cleared_cases = 0
    for cid in scored:
        b = store.get_case_bundle(cid)
        ov, audits, vtasks = evaluate_creative_clearance(b)
        if vtasks:
            visual_task_cases += 1
        if any(a.basis == "deterministic_fail" for a in audits):
            det_cleared_cases += 1
        dec = allocate_budget(b, creative_eligibility=ov)
        ab_res = analyze_completed_ab_tests(b)
        evaluate_peer_benchmarks(b)
        recs = build_creative_recommendations(b, [a.ad_variant_id for a in dec.allocations], b.ab_tests, audits)
        design_proposed_comparison(b, dec, ab_res, recs)
    assert det_cleared_cases >= 10
    assert visual_task_cases >= 10

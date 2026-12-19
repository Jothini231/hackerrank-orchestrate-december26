"""Phase 1 tests: cutoff-enforcing data layer, deterministic metrics with statuses, and output schemas."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent.data import CaseNotFoundError, DataAccessError, DataStore, MissingBriefError
from agent.metrics import (
    compute_ctr,
    compute_primary_metric,
    compute_secondary_metric,
    compute_video_segment_rates,
    evaluate_placement_metrics,
    pool_arm_metrics,
    to_decision_metric_item,
)
from agent.schemas import (
    ComparisonItem,
    DeliveryRecord,
    EvidenceRefItem,
    InternalMetricStatus,
    OUTPUT_COLUMNS,
    OutcomeSnapshot,
    OutputMetricStatus,
    OutputRow,
    RequestRecord,
    SecondarySnapshot,
    VideoSegmentRecord,
    make_fallback_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CLEANED_DB = REPO_ROOT / "code" / "cleaned" / "cleaned.sqlite"


@pytest.fixture(scope="module")
def store() -> DataStore:
    assert CLEANED_DB.is_file(), "Run code/agent/cleaning.py before Phase 1 tests."
    return DataStore(CLEANED_DB)


# ---------------------------------------------------------------------------
# Pure unit tests: metric edge cases & Hard Rule 4.7 statuses (Section 11)
# ---------------------------------------------------------------------------


def test_zero_impressions_ctr_undefined_not_zero():
    m = compute_ctr(clicks=0, impressions=0)
    assert m.internal_status == InternalMetricStatus.UNDEFINED
    assert m.output_status == OutputMetricStatus.UNAVAILABLE
    assert m.value is None


def test_zero_denominator_secondary_undefined_no_division_error():
    snap = SecondarySnapshot(
        report_id="sr_zero_den",
        delivery_id="d1",
        metric="return_rate",
        numerator=0,
        denominator=0,
        window_days=7,
        reported_on="2026-06-10",
        settles_on=None,
        delivery_date="2026-06-01",
        days_since_delivery=9,
    )
    ev = compute_secondary_metric(snap, "return_rate", "<=", 10.0, as_of="2026-06-10")
    assert ev.metric.internal_status == InternalMetricStatus.UNDEFINED
    assert ev.metric.output_status == OutputMetricStatus.UNAVAILABLE
    assert ev.metric.value is None
    assert ev.meets_limit is None
    assert ev.establishes_compliance is False


def test_zero_outcomes_cost_per_outcome_undefined_no_division_error():
    req = RequestRecord(
        case_id="c1",
        campaign_id="campaign_01",
        split="scored",
        question="Q",
        as_of="2026-06-10",
        decision_deadline="2026-06-12",
        budget_usd=100.0,
        objective="cost_per_outcome",
        success_event="ord",
        secondary_metric="ret",
        secondary_operator="<=",
        secondary_limit_pct=10.0,
    )
    deliv = DeliveryRecord(
        delivery_id="d1",
        scope_id="s1",
        ad_id="ad_1",
        case_id="c1",
        campaign_id="campaign_01",
        ad_source="campaign",
        delivery_date="2026-06-01",
        impressions=1000,
        clicks=50,
        spend_usd=100.0,
    )
    out = OutcomeSnapshot(
        report_id="o1",
        delivery_id="d1",
        event="ord",
        stage="outcome",
        count=0,
        reported_on="2026-06-05",
    )
    prim, _ = compute_primary_metric(req, deliv, out)
    assert prim.internal_status == InternalMetricStatus.UNDEFINED
    assert prim.output_status == OutputMetricStatus.UNAVAILABLE
    assert prim.value is None
    assert prim.qualifying_outcomes == 0


def test_missing_secondary_metric_not_compliant():
    ev = compute_secondary_metric(None, "return_rate", "<=", 10.0, as_of="2026-06-10")
    assert ev.metric.internal_status == InternalMetricStatus.MISSING
    assert ev.metric.output_status == OutputMetricStatus.UNAVAILABLE
    assert ev.metric.value is None
    assert ev.meets_limit is None
    assert ev.establishes_compliance is False


def test_immature_secondary_window_provisional_not_compliant():
    # Case 1: numeric count present, but only 2 days elapsed of a 7-day window -> partial_window
    snap_partial = SecondarySnapshot(
        report_id="sr_immature",
        delivery_id="d1",
        metric="seven_day_uninstall_rate",
        numerator=1,
        denominator=50,
        window_days=7,
        reported_on="2026-06-03",
        settles_on=None,
        delivery_date="2026-06-01",
        days_since_delivery=2,
    )
    ev = compute_secondary_metric(snap_partial, "seven_day_uninstall_rate", "<=", 10.0, as_of="2026-06-03")
    assert ev.metric.internal_status == InternalMetricStatus.PROVISIONAL
    assert ev.metric.output_status == OutputMetricStatus.PARTIAL_WINDOW
    assert ev.metric.value == 2.0  # reported for context, NOT compliance
    assert ev.meets_limit is None
    assert ev.establishes_compliance is False

    # Case 2: pending snapshot (numerator=None, settles_on in future) -> pending
    snap_pending = SecondarySnapshot(
        report_id="sr_pend",
        delivery_id="d1",
        metric="seven_day_uninstall_rate",
        numerator=None,
        denominator=28,
        window_days=7,
        reported_on="2026-06-05",
        settles_on="2026-06-08",
        delivery_date="2026-06-01",
        days_since_delivery=4,
    )
    ev_p = compute_secondary_metric(snap_pending, "seven_day_uninstall_rate", "<=", 10.0, as_of="2026-06-05")
    assert ev_p.metric.internal_status == InternalMetricStatus.PROVISIONAL
    assert ev_p.metric.output_status == OutputMetricStatus.PENDING
    assert ev_p.metric.value is None
    assert ev_p.meets_limit is None
    assert ev_p.establishes_compliance is False


def test_exact_rational_boundary_and_measured_zero():
    # 9399 / 10000 = 93.99% (would round to 94.00% at 1 decimal, must FAIL >= 94%)
    snap_just_under = SecondarySnapshot(
        report_id="sr_u",
        delivery_id="d1",
        metric="verif_rate",
        numerator=9399,
        denominator=10000,
        window_days=3,
        reported_on="2026-06-05",
        settles_on=None,
        delivery_date="2026-06-01",
        days_since_delivery=4,
    )
    ev_u = compute_secondary_metric(snap_just_under, "verif_rate", ">=", 94.0, as_of="2026-06-05")
    assert ev_u.metric.internal_status == InternalMetricStatus.MEASURED
    assert ev_u.meets_limit is False
    assert ev_u.establishes_compliance is False

    # Exact equality 94/100 >= 94% -> PASS
    snap_exact = snap_just_under.model_copy(update={"numerator": 94, "denominator": 100})
    ev_eq = compute_secondary_metric(snap_exact, "verif_rate", ">=", 94.0, as_of="2026-06-05")
    assert ev_eq.meets_limit is True
    assert ev_eq.establishes_compliance is True

    # Measured zero 0/25 <= 10% -> value=0.0, confirmed, PASS
    snap_zero = snap_just_under.model_copy(update={"numerator": 0, "denominator": 25})
    ev_z = compute_secondary_metric(snap_zero, "ret", "<=", 10.0, as_of="2026-06-05")
    assert ev_z.metric.internal_status == InternalMetricStatus.MEASURED
    assert ev_z.metric.output_status == OutputMetricStatus.CONFIRMED
    assert ev_z.metric.value == 0.0
    assert ev_z.meets_limit is True


def test_video_segment_rates_zero_playbacks_safe():
    seg_zero = VideoSegmentRecord(
        segment_report_id="v0",
        delivery_id="d1",
        segment_start_ms=0,
        segment_end_ms=3000,
        duration_ms=3000,
        segment_start_s=0.0,
        segment_end_s=3.0,
        delivery_window_start_ms=0,
        delivery_window_end_ms=3000,
        delivery_starts_at_zero=True,
        playbacks_at_start=0,
        playbacks_at_end=0,
        cta_clicks=0,
        reported_on="2026-06-01",
    )
    assert compute_video_segment_rates(seg_zero) == {"retention_pct": None, "cta_clicks_per_100_starts": None}


# ---------------------------------------------------------------------------
# Real-dataset integration tests: cutoff, snapshots, objectives, pooling
# ---------------------------------------------------------------------------


def test_cutoff_excludes_future_reports_case_01_and_case_59(store: DataStore):
    # case_01: as_of=2026-06-05; secondary-report_05 for delivery_04 is reported 2026-06-08 (excluded!)
    b01 = store.get_case_bundle("case_01")
    assert b01.cutoff_excluded_counts["secondary_reports"] >= 1
    assert b01.latest_secondaries["delivery_04"].report_id == "secondary-report_04"
    assert b01.latest_secondaries["delivery_04"].numerator is None
    pm04 = evaluate_placement_metrics(b01, "delivery_04")
    assert pm04.primary.value == 10.0
    assert pm04.secondary.metric.internal_status == InternalMetricStatus.PROVISIONAL
    assert pm04.secondary.metric.output_status == OutputMetricStatus.PENDING
    assert pm04.secondary.establishes_compliance is False

    # case_59: as_of=2026-07-24; outcome-report_1669 (2026-07-25) & ad-limit_738 (2026-07-25) MUST be excluded
    b59 = store.get_case_bundle("case_59")
    assert b59.cutoff_excluded_counts["outcome_reports"] >= 1
    assert b59.cutoff_excluded_counts["ad_limits"] >= 1
    assert b59.latest_outcomes["delivery_831"].report_id == "outcome-report_1666"
    assert b59.latest_outcomes["delivery_831"].count == 220
    assert b59.active_ad_limits[("scope_340", "ad_101")].limit_id == "ad-limit_737"
    assert b59.active_ad_limits[("scope_340", "ad_101")].parsed_contribution_usd == 9.20


def test_cumulative_snapshot_replaced_not_summed_and_block_projection_case_54(store: DataStore):
    # case_54: delivery_825 has outcome-report_1651 (228 on 2026-03-16) and outcome-report_1654 (108 on 2026-03-18)
    b54 = store.get_case_bundle("case_54")
    assert b54.latest_outcomes["delivery_825"].report_id == "outcome-report_1654"
    assert b54.latest_outcomes["delivery_825"].count == 108  # NOT 228 and NOT 336

    # Indivisible block floor projection: floor(150 * 108 / 1453.08) = floor(11.1487) = 11
    pm41 = evaluate_placement_metrics(b54, "delivery_825")
    assert pm41.primary.output_status == OutputMetricStatus.PROJECTED
    assert pm41.primary.value == 11
    assert pm41.projected_outcomes == 11
    assert pm41.reservation_price_usd == 150.0

    # ad_42: floor(71 * 156 / 1453.08) = floor(7.6224) = 7
    pm42 = evaluate_placement_metrics(b54, "delivery_826")
    assert pm42.primary.value == 7
    assert pm42.reservation_price_usd == 71.0


def test_pending_supersedes_prior_numeric_snapshot_case_189(store: DataStore):
    # case_189 (as_of=2026-11-13): delivery_947 has 85/98 on 11-09, NULL/98 on 11-12, 85/98 on 11-18 (post-as_of)
    b189 = store.get_case_bundle("case_189")
    assert b189.latest_secondaries["delivery_947"].report_id == "secondary-report_2517"
    assert b189.latest_secondaries["delivery_947"].numerator is None
    pm947 = evaluate_placement_metrics(b189, "delivery_947")
    assert pm947.secondary.metric.internal_status == InternalMetricStatus.PROVISIONAL
    assert pm947.secondary.metric.output_status == OutputMetricStatus.PENDING
    assert pm947.secondary.establishes_compliance is False

    # delivery_946 (ad_139) is settled at 50/60 = 83.33% >= 82%
    pm946 = evaluate_placement_metrics(b189, "delivery_946")
    assert pm946.secondary.metric.internal_status == InternalMetricStatus.MEASURED
    assert pm946.secondary.metric.value == 83.33
    assert pm946.secondary.meets_limit is True
    assert pm946.secondary.establishes_compliance is True


def test_future_effective_ad_limit_not_active_case_628(store: DataStore):
    b628 = store.get_case_bundle("case_628")
    # Active limit for (scope_1449, ad_81) is ad-limit_618 ($60, eff 2026-06-30), NOT ad-limit_620 ($160, eff 2026-07-06)
    act = b628.active_ad_limits[("scope_1449", "ad_81")]
    assert act.limit_id == "ad-limit_618"
    assert act.max_spend_usd == 60.0
    fut = b628.future_ad_limits[("scope_1449", "ad_81")]
    assert any(x.limit_id == "ad-limit_620" for x in fut)


def test_net_value_variants_case_27_case_36_case_59(store: DataStore):
    # Standard CSV outcome_value_usd ($42) in case_27
    b27 = store.get_case_bundle("case_27")
    did_124 = next(d.delivery_id for d in b27.deliveries.values() if d.ad_id == "ad_124" and d.scope_id == "scope_26")
    pm124 = evaluate_placement_metrics(b27, did_124)
    assert pm124.primary.value == 620.0
    assert pm124.primary.output_status == OutputMetricStatus.CONFIRMED

    # Embedded question contributions ($22 for ad_09, $25 for ad_11) in case_36
    b36 = store.get_case_bundle("case_36")
    assert b36.request.active_question_contributions == {"ad_09": 22.0, "ad_11": 25.0}
    pm09 = evaluate_placement_metrics(b36, "delivery_2372")
    assert pm09.unit_contribution_usd == 22.0
    assert pm09.primary.value == round(280 * 22.0 - 1340.64, 2)

    # Full-budget alternative with incentive_cost_usd ($0.55) in case_59
    b59 = store.get_case_bundle("case_59")
    pm101 = evaluate_placement_metrics(b59, "delivery_832")
    # floor(135 * 160 / 1024.2) = floor(21.0896) = 21; 21 * (9.20 - 0.55) - 135 = 46.65
    assert pm101.projected_outcomes == 21
    assert pm101.projected_net_value_usd == 46.65
    assert pm101.primary.output_status == OutputMetricStatus.PROJECTED


def test_uncertainty_bounds_case_642_passes_case_643_fails(store: DataStore):
    b642 = store.get_case_bundle("case_642")
    pm642 = evaluate_placement_metrics(b642, "delivery_2483")
    assert pm642.secondary.best_case_pct == 0.0
    assert pm642.secondary.worst_case_pct == 2.0
    assert pm642.secondary.max_tolerable_additional == 2
    assert pm642.secondary.meets_limit is True
    assert pm642.secondary.establishes_compliance is True

    b643 = store.get_case_bundle("case_643")
    pm643 = evaluate_placement_metrics(b643, "delivery_2486")
    assert pm643.secondary.best_case_pct == 1.0
    assert pm643.secondary.worst_case_pct == 3.0
    assert pm643.secondary.max_tolerable_additional == 1
    assert pm643.secondary.meets_limit is False
    assert pm643.secondary.establishes_compliance is False


def test_pool_arm_metrics_sums_raw_counts_case_412(store: DataStore):
    b412 = store.get_case_bundle("case_412")
    ab = b412.ab_tests[0]
    assert ab.comparison_id == "ab-test_412"
    assert ab.poolability == "poolable"
    pooled = pool_arm_metrics(b412, ab.arm_02_deliveries)
    d1, d2 = (b412.deliveries[did] for did in ab.arm_02_deliveries)
    assert pooled.spend_usd == round(d1.spend_usd + d2.spend_usd, 2)
    assert pooled.impressions == d1.impressions + d2.impressions
    o1 = b412.latest_outcomes[d1.delivery_id].count
    o2 = b412.latest_outcomes[d2.delivery_id].count
    assert pooled.qualifying_outcomes == o1 + o2
    assert pooled.primary.value == round(pooled.spend_usd / (o1 + o2), 2)


# ---------------------------------------------------------------------------
# Output schema & Section 9 fallback row tests
# ---------------------------------------------------------------------------


def test_output_row_serialization_and_fallback_rows(store: DataStore):
    b01 = store.get_case_bundle("case_01")
    dm_item = to_decision_metric_item(evaluate_placement_metrics(b01, "delivery_04"))
    row = OutputRow(
        case_id="case_01",
        allocations=[],
        unallocated_budget_usd=180.0,
        decision_metrics=[dm_item],
        evidence_refs=[EvidenceRefItem(source_id="secondary-report_04", detail="Pending until 2026-06-08")],
        rationale="Pending Seattle text secondary report cannot support spend.",
    )
    csv_dict = row.to_csv_dict()
    assert tuple(csv_dict.keys()) == OUTPUT_COLUMNS
    dm_parsed = json.loads(csv_dict["decision_metrics_json"])
    assert dm_parsed[0]["secondary"]["value"] is None
    assert dm_parsed[0]["secondary"]["meets_limit"] is None
    assert dm_parsed[0]["secondary"]["status"] == "pending"

    # ComparisonItem validation: proposed must have null comparison_id; analyzed must have non-null
    with pytest.raises(ValidationError):
        ComparisonItem(status="proposed", comparison_id="ab-1", arms=["A", "B"], varied=["x"], held_fixed=["y"])
    with pytest.raises(ValidationError):
        ComparisonItem(status="analyzed", comparison_id=None, arms=["A", "B"], varied=["x"], held_fixed=["y"])

    # Fallback row with known budget
    fb = make_fallback_row(
        case_id="case_999",
        known_budget_usd=150.0,
        failure_category="missing_brief",
        detail="Campaign brief not found.",
        needed_for_plan="Provide campaign brief markdown.",
    )
    fb_dict = fb.to_csv_dict()
    assert fb_dict["allocations_json"] == "[]"
    assert fb_dict["unallocated_budget_usd"] == 150
    assert "missing_brief" in fb_dict["rationale"]

    # Fallback row with unparseable budget -> null (never guessed!)
    fb_null = make_fallback_row(
        case_id="case_998",
        known_budget_usd=None,
        failure_category="unparseable_budget",
        detail="Budget string was invalid.",
        needed_for_plan="Supply a valid numeric budget_usd.",
    )
    assert fb_null.to_csv_dict()["unallocated_budget_usd"] == "null"


def test_datastore_error_handling(tmp_path):
    with pytest.raises(DataAccessError):
        DataStore(tmp_path / "does_not_exist.sqlite")

    # Missing case & missing brief
    db = tmp_path / "tiny.sqlite"
    with sqlite3.connect(db) as c:
        c.execute(
            "CREATE TABLE requests_clean (case_id TEXT, campaign_id TEXT, split TEXT, question TEXT, as_of TEXT, "
            "decision_deadline TEXT, budget_usd_num REAL, objective TEXT, success_event TEXT, "
            "outcome_value_usd_num REAL, incentive_cost_usd_num REAL, secondary_metric TEXT, "
            "secondary_operator TEXT, secondary_limit_pct_num REAL, is_indivisible_block INT, "
            "is_full_budget_alternative INT, requires_positive_net_value INT, shared_cap_json TEXT, "
            "question_contributions_json TEXT, question_test_media_per_arm_usd REAL, "
            "question_test_setup_fee_usd REAL, question_test_deadline TEXT, uncertainty_audit_json TEXT, "
            "asks_forecast INT, asks_creative_brief INT, asks_followup_test INT, asks_language_check INT, "
            "asks_peer_benchmark INT, asks_video_window INT)"
        )
        c.execute("CREATE TABLE campaign_briefs_clean (campaign_id TEXT)")
        c.execute(
            "INSERT INTO requests_clean VALUES ('c_nobrief','campaign_99','scored','Q','2026-06-05','2026-06-07',"
            "100.0,'cost_per_outcome','ev',NULL,NULL,'sm','<=',10.0,0,0,0,'[]','[]',NULL,NULL,NULL,NULL,0,0,0,0,0,0)"
        )
    ds = DataStore(db)
    with pytest.raises(CaseNotFoundError):
        ds.get_case_bundle("no_such_case")
    with pytest.raises(MissingBriefError):
        ds.get_case_bundle("c_nobrief")

"""Phase 0.5 tests for deterministic cleaning, validation, parsing, and quarantine."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from agent.cleaning import (
    detect_copy_language,
    normalize_age_band,
    normalize_bcp47_base,
    parse_ad_limit_reason,
    parse_question_structured,
    run_cleaning_pipeline,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"


# ---------------------------------------------------------------------------
# Pure unit tests
# ---------------------------------------------------------------------------


def test_detect_copy_language_separates_scripts_and_spanish_vietnamese():
    assert detect_copy_language("In Panchvati, Nashik? Visit the Amul Scooping Parlour.") == "en"
    assert detect_copy_language("पंचवटी, नाशिकमध्ये आहात? अमूल स्कूपिंग पार्लरला भेट द्या.") == "mr"
    assert detect_copy_language("ఫ్లిప్‌కార్ట్‌లో కొత్తవారా? యాప్‌లో మొదటి ఆర్డర్ ఆఫర్ చూసి.") == "te"
    assert (
        detect_copy_language(
            "Prueba el proceso de Payment Link en modo de prueba. Comparte tu enlace, ábrelo como si fueras un cliente."
        )
        == "es"
    )
    assert (
        detect_copy_language("🪄TRIPLE MINT JOY ❄️ Phép màu chẳng ở đâu xa, nằm ngay trong bộ ba Mint Series!")
        == "vi"
    )
    assert detect_copy_language(None) == "missing"
    assert detect_copy_language("   ") == "missing"


def test_normalize_helpers():
    assert normalize_age_band("25\u201344") == "25-44"
    assert normalize_age_band("18+") == "18+"
    assert normalize_age_band(None) is None
    assert normalize_bcp47_base("mr-IN") == "mr"
    assert normalize_bcp47_base("en-US") == "en"
    assert normalize_bcp47_base(None) is None


def test_parse_question_structured_rules():
    # Embedded per-ad signed contribution (case_36 style)
    p36 = parse_question_structured(
        "The signed contribution terms published and effective on 2026-12-15 are "
        "$22 per qualifying unit for ad_09 and $25 for ad_11.",
        "2026-12-16",
    )
    assert json.loads(p36["question_contributions_json"]) == [
        {"effective_on": "2026-12-15", "ad_id": "ad_09", "contribution_usd": 22.0},
        {"effective_on": "2026-12-15", "ad_id": "ad_11", "contribution_usd": 25.0},
    ]

    # Shared cap with temporal history (case_82 style)
    p82 = parse_question_structured(
        "The shared cap covers ad_135 and ad_136 together. "
        "The shared cap published and effective on 2026-09-29 was $133. "
        "The shared cap published and effective on 2026-10-05 is $110.",
        "2026-10-06",
    )
    assert json.loads(p82["shared_cap_json"]) == [
        {"ad_ids": ["ad_135", "ad_136"], "effective_on": "2026-09-29", "cap_usd": 133.0},
        {"ad_ids": ["ad_135", "ad_136"], "effective_on": "2026-10-05", "cap_usd": 110.0},
    ]

    # Test price + setup fee (case_121 style)
    p121 = parse_question_structured(
        "A useful comparison requires at least $27 of media per arm plus a one-time $6 setup fee.",
        "2026-09-23",
    )
    assert p121["question_test_media_per_arm_usd"] == 27.0
    assert p121["question_test_setup_fee_usd"] == 6.0

    # Worst-case uncertainty audit (case_642 style)
    p642 = parse_question_structured(
        "It covers a fixed 100-checkout cohort: 98 have been adjudicated and two are unresolved. "
        "The audit handoff records 0 misroutes among the 98 adjudicated checkouts. "
        "Require the Spanish variant's worst-case rate to be at or below the 2% limit before spending today.",
        "2026-10-24",
    )
    ua = json.loads(p642["uncertainty_audit_json"])
    assert ua["cohort_size"] == 100
    assert ua["adjudicated"] == 98
    assert ua["unresolved"] == 2
    assert ua["observed_events"] == 0
    assert ua["require_worst_case_within_limit"] is True

    # Plain question should not invent rules
    plain = parse_question_structured("Choose the best ad for Boston.", "2026-06-05")
    assert plain["is_indivisible_block"] == 0
    assert plain["shared_cap_json"] == "[]"
    assert plain["question_contributions_json"] == "[]"
    assert plain["question_test_media_per_arm_usd"] is None
    assert plain["uncertainty_audit_json"] is None


def test_parse_ad_limit_reason_rules_and_uncertainty():
    # Indivisible block
    r_ind = parse_ad_limit_reason(
        "Signed indivisible booking for the next flight: $150 total, one market and ad. No partial placement.",
        2026,
    )
    assert r_ind["is_indivisible_block"] == 1
    assert r_ind["indivisible_block_price_usd"] == 150.0
    assert r_ind["parse_status"] == "parsed"

    # Per-ad signed contribution
    r_con = parse_ad_limit_reason(
        "Signed account finance terms for this full $135 booking. Contribution is $9.20 per qualifying order.",
        2026,
    )
    assert r_con["parsed_contribution_usd"] == 9.20
    assert r_con["parse_status"] == "parsed"

    # Single-slot test quote (case_50)
    r_slot = parse_ad_limit_reason(
        "Signed placement clearance for the current rollout. The separate New York test slot is January 28. "
        "The agreed media floor is $22 for each arm and the experiment readout setup is $6 once. "
        "Each arm must book 15 distinct eligible recipients, with 34 available per arm in total and "
        "18 assigned per arm per day. Allow two days after delivery for fulfillment and eligibility reports. "
        "Compute the result date by adding full delivery days and then full review days to the start date.",
        2026,
    )
    slots = json.loads(r_slot["parsed_test_quote_json"])
    assert len(slots) == 1
    assert slots[0]["start_date"] == "2026-01-28"
    assert slots[0]["media_per_arm_usd"] == 22.0
    assert slots[0]["setup_fee_usd"] == 6.0
    assert slots[0]["total_cost_usd"] == 50.0
    assert slots[0]["required_per_arm"] == 15
    assert slots[0]["available_per_arm"] == 34
    assert slots[0]["daily_per_arm"] == 18
    assert slots[0]["review_days"] == 2

    # Unrecognized dollar rule -> uncertain, never guessed
    r_unc = parse_ad_limit_reason("Special vendor rebate tier of $17.50 applies under bespoke addendum.", 2026)
    assert r_unc["parse_status"] == "uncertain"
    assert r_unc["parsed_contribution_usd"] is None
    assert r_unc["indivisible_block_price_usd"] is None


# ---------------------------------------------------------------------------
# End-to-end integration test on immutable dataset/
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def cleaned_run(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("cleaned")
    report_path = out_dir / "data_quality_report.md"
    summary = run_cleaning_pipeline(DATASET_DIR, out_dir, report_path)
    conn = sqlite3.connect(out_dir / "cleaned.sqlite")
    conn.row_factory = sqlite3.Row
    yield summary, conn, report_path
    conn.close()


def test_full_dataset_row_counts_and_zero_quarantine(cleaned_run):
    summary, conn, report_path = cleaned_run
    rc = summary["row_counts"]
    assert rc["requests_clean"] == 537
    assert rc["campaign_briefs_clean"] == 30
    assert rc["ads_clean"] == 221
    assert rc["case_scopes_clean"] == 1239
    assert rc["delivery_report_clean"] == 2155
    assert rc["outcome_reports_clean"] == 4571
    assert rc["secondary_reports_clean"] == 2193
    assert rc["ad_limits_clean"] == 792
    assert rc["video_segment_metrics_clean"] == 594
    assert rc["ab_test_arms_clean"] == 210
    assert rc["ab_tests_clean"] == 98
    assert rc["peer_benchmarks_clean"] == 45
    assert rc["quarantine"] == 0
    assert report_path.is_file()


def test_null_vs_zero_and_post_as_of_retained(cleaned_run):
    summary, conn, _ = cleaned_run
    # Outcome NULL vs 0 preserved
    out_nulls = conn.execute("SELECT COUNT(*) FROM outcome_reports_clean WHERE count IS NULL").fetchone()[0]
    out_zeros = conn.execute("SELECT COUNT(*) FROM outcome_reports_clean WHERE count = 0").fetchone()[0]
    assert out_nulls == 62
    assert out_zeros == 40

    # Secondary NULL vs 0 preserved
    sec_nulls = conn.execute("SELECT COUNT(*) FROM secondary_reports_clean WHERE numerator IS NULL").fetchone()[0]
    sec_zeros = conn.execute("SELECT COUNT(*) FROM secondary_reports_clean WHERE numerator = 0").fetchone()[0]
    assert sec_nulls == 77
    assert sec_zeros == 95

    # Cutoff is query-time: post-as_of rows are flagged, NOT deleted
    assert summary["traps"]["post_as_of_outcome_reports"] == 54
    assert summary["traps"]["post_as_of_secondary_reports"] == 71
    assert summary["traps"]["post_as_of_ad_limits"] == 116
    assert summary["traps"]["future_effective_ad_limits_reported_in_cutoff"] == 68

    # case_189 pending superseding numeric snapshot flagged
    row189 = conn.execute(
        "SELECT supersedes_prior_numeric_with_pending FROM secondary_reports_clean WHERE report_id='secondary-report_2517'"
    ).fetchone()
    assert row189["supersedes_prior_numeric_with_pending"] == 1


def test_media_languages_video_and_ab_classifications(cleaned_run):
    summary, conn, _ = cleaned_run
    # All media verified on disk, 6 carousel ads split
    assert conn.execute("SELECT COUNT(*) FROM ads_clean WHERE all_media_exist_on_disk = 0").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM ads_clean WHERE media_type = 'carousel_images'").fetchone()[0] == 6

    # ad_copy_language separate from case_scopes.language
    ad188 = conn.execute("SELECT ad_copy_language FROM ads_clean WHERE ad_id='ad_188'").fetchone()
    ad71 = conn.execute("SELECT ad_copy_language FROM ads_clean WHERE ad_id='ad_71'").fetchone()
    assert ad188["ad_copy_language"] == "mr"
    assert ad71["ad_copy_language"] == "en"

    # Trimmed video window anchored to 0ms (case_126 delivery_2016)
    v2016 = conn.execute(
        "SELECT DISTINCT delivery_window_start_ms, delivery_window_end_ms, delivery_starts_at_zero "
        "FROM video_segment_metrics_clean WHERE delivery_id='delivery_2016'"
    ).fetchone()
    assert v2016["delivery_window_start_ms"] == 6300
    assert v2016["delivery_window_end_ms"] == 11500
    assert v2016["delivery_starts_at_zero"] == 0

    # A/B test poolability & isolation checks
    ab52 = conn.execute("SELECT poolability, is_isolating FROM ab_tests_clean WHERE comparison_id='ab-test_52'").fetchone()
    ab412 = conn.execute("SELECT poolability, is_isolating FROM ab_tests_clean WHERE comparison_id='ab-test_412'").fetchone()
    ab112 = conn.execute("SELECT is_isolating, diff_copy, diff_cta FROM ab_tests_clean WHERE comparison_id='ab-test_112'").fetchone()
    ab01 = conn.execute("SELECT is_isolating FROM ab_tests_clean WHERE comparison_id='ab-test_01'").fetchone()
    assert ab52["poolability"] == "non_poolable" and ab52["is_isolating"] == 0
    assert ab412["poolability"] == "poolable" and ab412["is_isolating"] == 1
    assert ab112["is_isolating"] == 0 and ab112["diff_copy"] == 1 and ab112["diff_cta"] == 1
    assert ab01["is_isolating"] == 1

    # Non-comparable past campaign extract (case_142 delivery_2039)
    o4285 = conn.execute(
        "SELECT definition_category, is_non_comparable_extract FROM outcome_reports_clean WHERE report_id='outcome-report_4285'"
    ).fetchone()
    assert o4285["definition_category"] == "funnel_reporting_window_extract"
    assert o4285["is_non_comparable_extract"] == 1

    # Zero uncertain ad_limits parses on current dataset
    assert summary["traps"]["ad_limits_uncertain_parse"] == 0


# ---------------------------------------------------------------------------
# Synthetic quarantine test (proves bad rows are quarantined, never silently dropped)
# ---------------------------------------------------------------------------


def test_quarantine_catches_impossible_and_orphan_rows(tmp_path):
    ds = tmp_path / "mini_dataset"
    (ds / "campaign_briefs").mkdir(parents=True)
    (ds / "media").mkdir(parents=True)
    (ds / "media" / "ok.jpg").write_bytes(b"fake")

    (ds / "campaign_briefs" / "test.md").write_text(
        "# Test · Campaign\n\n- **Campaign ID** `campaign_01`\n\n"
        "## What the campaign is about\nTest.\n\n"
        "## Success criteria\n- **Primary metric** CPO\n- **Qualifying outcome** One order\n\n"
        "## Budget\n- **Total budget** USD 100.\n- **Testing allowance** Up to USD 50.\n- **Decision deadline** 2 days.\n",
        encoding="utf-8",
    )

    req_header = [
        "case_id", "campaign_id", "question", "as_of", "decision_deadline", "budget_usd",
        "objective", "success_event", "outcome_value_usd", "incentive_cost_usd",
        "secondary_metric", "secondary_operator", "secondary_limit_pct",
    ]
    with open(ds / "marketing_requests.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(req_header)
        w.writerow(["case_1", "campaign_01", "Q", "2026-06-05", "2026-06-07", "100", "cost_per_outcome", "order", "", "", "ret", "<=", "10"])
        w.writerow(["case_bad_date", "campaign_01", "Q", "06/05/2026", "2026-06-07", "100", "cost_per_outcome", "order", "", "", "ret", "<=", "10"])
    with open(ds / "sample_marketing_requests.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(req_header)

    def mkdb(name, ddl, rows):
        with sqlite3.connect(ds / name) as c:
            c.execute(ddl)
            if rows:
                ph = ",".join("?" * len(rows[0]))
                c.executemany(f"INSERT INTO {name.replace('.sqlite','')} VALUES ({ph})", rows)

    mkdb(
        "ads.sqlite",
        "CREATE TABLE ads (ad_id TEXT, campaign_id TEXT, ad_copy TEXT, cta TEXT, media_path TEXT, ad_source TEXT, brand TEXT)",
        [
            ("ad_1", "campaign_01", "Buy now", "Shop", "media/ok.jpg", "campaign", "B"),
            ("ad_missing_media", "campaign_01", "Buy", "Shop", "media/nope.jpg", "campaign", "B"),
        ],
    )
    mkdb(
        "case_scopes.sqlite",
        "CREATE TABLE case_scopes (scope_id TEXT, case_id TEXT, country TEXT, region TEXT, audience TEXT, platform TEXT, channel TEXT, device TEXT, os TEXT, language TEXT, age_band TEXT, eligible INT, max_spend_usd REAL)",
        [("scope_1", "case_1", "US", "NY", "all", "Facebook", "facebook_feed", "mobile", "iOS", "en-US", "18+", 1, 100.0)],
    )
    mkdb(
        "delivery_report.sqlite",
        "CREATE TABLE delivery_report (delivery_id TEXT, scope_id TEXT, delivery_date TEXT, impressions INT, clicks INT, interactions INT, video_starts INT, spend_usd REAL, ad_id TEXT)",
        [
            ("d_ok", "scope_1", "2026-06-01", 100, 10, 15, None, 50.0, "ad_1"),
            ("d_bad_clicks", "scope_1", "2026-06-01", 10, 50, 50, None, 50.0, "ad_1"),
            ("d_orphan", "scope_999", "2026-06-01", 100, 10, 15, None, 50.0, "ad_1"),
        ],
    )
    mkdb(
        "outcome_reports.sqlite",
        "CREATE TABLE outcome_reports (report_id TEXT, delivery_id TEXT, event TEXT, stage TEXT, count INT, reported_on TEXT, settles_on TEXT, measurement_definition TEXT)",
        [("o_1", "d_ok", "order", "outcome", 5, "2026-06-02", None, None)],
    )
    mkdb(
        "secondary_reports.sqlite",
        "CREATE TABLE secondary_reports (report_id TEXT, delivery_id TEXT, metric TEXT, numerator INT, denominator INT, window_days INT, reported_on TEXT, settles_on TEXT)",
        [
            ("s_ok", "d_ok", "ret", 1, 20, 3, "2026-06-04", None),
            ("s_bad", "d_ok", "ret", 25, 20, 3, "2026-06-04", None),
        ],
    )
    mkdb(
        "ad_limits.sqlite",
        "CREATE TABLE ad_limits (limit_id TEXT, scope_id TEXT, ad_id TEXT, max_spend_usd REAL, remaining_capacity INT, effective_on TEXT, reported_on TEXT, reason TEXT)",
        [("l_1", "scope_1", "ad_1", 80.0, None, "2026-06-05", "2026-06-05", "Cleared.")],
    )
    mkdb(
        "ab_tests.sqlite",
        "CREATE TABLE ab_tests (comparison_id TEXT, arm_id TEXT, delivery_id TEXT, assignment_method TEXT, changed_element TEXT, held_fixed TEXT, reported_on TEXT)",
        [],
    )
    mkdb(
        "video_segment_metrics.sqlite",
        "CREATE TABLE video_segment_metrics (segment_report_id TEXT, delivery_id TEXT, segment_start_ms INT, segment_end_ms INT, playbacks_at_start INT, playbacks_at_end INT, cta_clicks INT, reported_on TEXT)",
        [("v_1", "d_ok", 0, 1000, 100, 80, 5, "2026-06-02")],
    )

    cleaned_dir = tmp_path / "cleaned_mini"
    summary = run_cleaning_pipeline(ds, cleaned_dir)
    assert summary["row_counts"]["quarantine"] == 5

    with sqlite3.connect(cleaned_dir / "cleaned.sqlite") as c:
        codes = {(r[0], r[1], r[2]) for r in c.execute("SELECT table_name, record_id, reason_code FROM quarantine")}
    assert ("requests", "case_bad_date", "INVALID_DATE") in codes
    assert ("ads", "ad_missing_media", "MISSING_MEDIA_FILE") in codes
    assert ("delivery_report", "d_bad_clicks", "CLICKS_GT_IMPRESSIONS") in codes
    assert ("delivery_report", "d_orphan", "ORPHAN_SCOPE_ID") in codes
    assert ("secondary_reports", "s_bad", "NUMERATOR_GT_DENOMINATOR") in codes

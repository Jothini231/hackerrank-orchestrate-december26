"""Phase 4 tests: LLM client, retries, caching, hallucination guard, traces, fallbacks, resume, and 500-row integrity."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

import main as cli_main
from agent.data import DataStore
from agent.llm import LLMClient, NarrativeLLMOutput
from agent.planner import plan_case
from agent.schemas import OUTPUT_COLUMNS
from agent.trace import TraceWriter

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
CLEANED_DIR = REPO_ROOT / "code" / "cleaned"
CLEANED_DB = CLEANED_DIR / "cleaned.sqlite"


@pytest.fixture(scope="module")
def store() -> DataStore:
    assert CLEANED_DB.is_file()
    return DataStore(CLEANED_DB)


def test_llm_unavailable_produces_deterministic_baseline_plan(store: DataStore, tmp_path):
    def broken_transport(*args, **kwargs):
        raise ConnectionError("LLM API unreachable")

    llm = LLMClient(enabled=True, provider="anthropic", cache_dir=tmp_path / "cache", transport=broken_transport)
    tracer = TraceWriter(tmp_path / "traces")
    row, tr = plan_case("case_50", store, llm=llm, tracer=tracer)

    assert tr.is_fallback is False
    assert tr.narrative_source == "templated"
    assert tr.self_check_passed is True
    assert len(row.allocations) >= 1
    assert tracer.trace_path("case_50").is_file()
    assert tracer.read_trace("case_50").case_id == "case_50"


def test_invalid_llm_json_retried_max_2_then_templated(store: DataStore, tmp_path):
    call_count = {"n": 0}

    def bad_json_transport(provider, model, sys_p, user_p, images):
        call_count["n"] += 1
        return ("NOT VALID JSON AT ALL {{{", 100, 20)

    llm = LLMClient(
        enabled=True,
        provider="anthropic",
        cache_dir=tmp_path / "cache",
        max_retries=2,
        transport=bad_json_transport,
    )
    tracer = TraceWriter(tmp_path / "traces")
    row, tr = plan_case("case_585", store, llm=llm, tracer=tracer)

    assert call_count["n"] == 3  # 1 initial + 2 retries
    assert tr.is_fallback is False  # degraded narrative, NOT a failed case
    assert tr.narrative_source == "templated"
    assert len(tr.llm_calls) == 3
    assert all(not c.success for c in tr.llm_calls)
    assert len(row.allocations) == 2


def test_valid_llm_json_and_on_disk_cache(store: DataStore, tmp_path):
    call_count = {"n": 0}

    def ok_transport(provider, model, sys_p, user_p, images):
        call_count["n"] += 1
        return (
            json.dumps(
                {
                    "rationale": "Allocate $75 to ad_118 in scope_1035 and $35 to ad_118 in scope_1036; leave $40 unallocated after scope caps."
                }
            ),
            250,
            40,
        )

    cache_dir = tmp_path / "cache"
    llm = LLMClient(enabled=True, provider="anthropic", cache_dir=cache_dir, transport=ok_transport)
    tracer = TraceWriter(tmp_path / "traces")

    row1, tr1 = plan_case("case_585", store, llm=llm, tracer=tracer)
    assert call_count["n"] == 1
    assert tr1.narrative_source == "llm"
    assert tr1.llm_calls[0].cached is False
    assert tr1.llm_calls[0].input_tokens == 250

    row2, tr2 = plan_case("case_585", store, llm=llm, tracer=tracer)
    assert call_count["n"] == 1  # served from on-disk cache!
    assert tr2.narrative_source == "llm"
    assert tr2.llm_calls[0].cached is True
    assert row1.rationale == row2.rationale


def test_llm_hallucinated_id_rejected_back_to_templated(store: DataStore, tmp_path):
    def hallucinating_transport(provider, model, sys_p, user_p, images):
        return (
            json.dumps({"rationale": "Fund ad_99999 in scope_99999 because it had the best return rate."}),
            200,
            30,
        )

    llm = LLMClient(enabled=True, provider="anthropic", cache_dir=tmp_path / "cache", transport=hallucinating_transport)
    tracer = TraceWriter(tmp_path / "traces")
    row, tr = plan_case("case_585", store, llm=llm, tracer=tracer)

    assert tr.is_fallback is False
    assert tr.narrative_source == "templated"
    assert "ad_99999" not in row.rationale


def test_unrecoverable_error_emits_schema_valid_fallback_row(tmp_path):
    # Create a tiny DB missing the campaign brief for case_missing_brief
    db = tmp_path / "broken.sqlite"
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
            "INSERT INTO requests_clean VALUES ('case_missing_brief','campaign_99','scored','Q','2026-06-05',"
            "'2026-06-07',175.0,'cost_per_outcome','ev',NULL,NULL,'sm','<=',10.0,0,0,0,'[]','[]',NULL,NULL,NULL,NULL,0,0,0,0,0,0)"
        )
    ds = DataStore(db)
    tracer = TraceWriter(tmp_path / "traces")
    row, tr = plan_case("case_missing_brief", ds, tracer=tracer)

    assert tr.is_fallback is True
    assert tr.failure_category == "missing_brief"
    assert tr.error_traceback is not None
    d = row.to_csv_dict()
    assert d["allocations_json"] == "[]"
    assert d["unallocated_budget_usd"] == 175
    assert "missing_brief" in d["rationale"]


def test_500_row_integrity_with_injected_failures_and_resume(tmp_path):
    # Copy marketing_requests.csv into a temp dataset dir? Even simpler: inject 2 bad rows into a temp copy of CSV
    # while keeping cleaned.sqlite pointing at the real 500 cases, and verify 500-row integrity!
    tmp_ds = tmp_path / "ds"
    tmp_ds.mkdir()
    orig_rows = list(csv.DictReader(open(DATASET_DIR / "marketing_requests.csv", encoding="utf-8")))
    assert len(orig_rows) == 500

    # Inject 2 failure conditions on copies of row 0 and row 1:
    # row 0: unparseable budget ("TBD") -> fallback with unallocated_budget_usd = "null"
    # row 1: nonexistent case_id ("case_injected_missing") -> fallback with known budget
    mod_rows = [dict(r) for r in orig_rows]
    mod_rows[0]["budget_usd"] = "TBD"
    mod_rows[1]["case_id"] = "case_injected_missing"

    with open(tmp_ds / "marketing_requests.csv", "w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=list(orig_rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(mod_rows)

    out_csv = tmp_path / "out_500.csv"
    traces_dir = tmp_path / "traces"
    counts = cli_main.run_batch(
        dataset_dir=tmp_ds,
        cleaned_dir=CLEANED_DIR,
        traces_dir=traces_dir,
        cache_dir=tmp_path / "cache",
        output_path=out_csv,
        no_llm=True,
    )
    assert counts["total"] == 500
    assert counts["fallbacks"] == 2

    raw_bytes = out_csv.read_bytes()
    assert b"\r\n" not in raw_bytes  # pure LF line endings

    with open(out_csv, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == list(OUTPUT_COLUMNS)
        out_rows = list(reader)

    assert len(out_rows) == 500
    assert [r["case_id"] for r in out_rows] == [r["case_id"] for r in mod_rows]

    # Row 0: unparseable budget -> fallback with "null", empty allocations
    assert out_rows[0]["allocations_json"] == "[]"
    assert out_rows[0]["unallocated_budget_usd"] == "null"
    assert "unparseable_budget" in out_rows[0]["rationale"]

    # Row 1: missing case -> fallback with known budget from CSV
    assert out_rows[1]["allocations_json"] == "[]"
    assert float(out_rows[1]["unallocated_budget_usd"]) == float(mod_rows[1]["budget_usd"])
    assert "case_not_found" in out_rows[1]["rationale"]

    # Every JSON cell across all 500 rows parses cleanly as a list
    for r in out_rows:
        for col in [
            "allocations_json",
            "decision_metrics_json",
            "creative_recommendations_json",
            "comparisons_json",
            "evidence_refs_json",
        ]:
            assert "\n" not in r[col]
            assert isinstance(json.loads(r[col]), list)

    # Verify --resume reuses all 500 completed rows without reprocessing
    counts_res = cli_main.run_batch(
        dataset_dir=tmp_ds,
        cleaned_dir=CLEANED_DIR,
        traces_dir=traces_dir,
        cache_dir=tmp_path / "cache",
        output_path=out_csv,
        resume=True,
        no_llm=True,
    )
    assert counts_res["resumed"] == 500
    assert counts_res["processed"] == 0


def test_pooled_arm_individual_report_ids_cited_in_evidence_refs(store: DataStore, tmp_path):
    row, tr = plan_case("case_639", store, tracer=TraceWriter(tmp_path / "traces"))
    ref_ids = {r.source_id for r in row.evidence_refs}
    assert "ab-test_639" in ref_ids
    # Every individual report ID for pooled arm_02 (delivery_2473 + delivery_2475) must be cited
    b = store.get_case_bundle("case_639")
    for did in ["delivery_2472", "delivery_2473", "delivery_2475"]:
        assert b.latest_outcomes[did].report_id in ref_ids
        assert b.latest_secondaries[did].report_id in ref_ids
    assert tr.self_check_passed is True

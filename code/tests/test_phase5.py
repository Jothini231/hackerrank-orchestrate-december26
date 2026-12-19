"""Phase 5 pytest suite: independent deterministic evaluator, seeded-failure proofs, soft judge, and reports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.data import DataStore
from agent.llm import LLMClient
from agent.planner import plan_case
from agent.schemas import OUTPUT_COLUMNS, make_fallback_row
from agent.trace import CaseTrace, LLMCallRecord, TraceWriter
from evaluator.checks import check_batch_integrity, evaluate_case_deterministic
from evaluator.judge import run_soft_judge
from evaluator.run_eval import evaluate_batch, render_evaluation_md, render_usage_report_md
from evaluator.seeded_failures import build_all_seeded_cases
from main import run_batch

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
CLEANED_DB = REPO_ROOT / "code" / "cleaned" / "cleaned.sqlite"


@pytest.fixture(scope="module")
def store() -> DataStore:
    assert CLEANED_DB.is_file(), "cleaned.sqlite must exist before Phase 5 tests"
    return DataStore(CLEANED_DB)


def test_all_seven_seeded_failures_and_valid_fallback(store: DataStore) -> None:
    """Section 12: prove evaluator catches all 7 seeded failures and marks valid fallback as FAIL (not malformed)."""
    seeded = build_all_seeded_cases(store)
    assert len(seeded) == 8

    for sc in seeded:
        verdict = evaluate_case_deterministic(
            case_id=sc.case_id,
            row=sc.row,
            store=store,
            trace=sc.trace,
        )
        codes = {f.code for f in verdict.findings}
        assert verdict.verdict == sc.expected_verdict, (
            f"Seeded case '{sc.name}' expected {sc.expected_verdict}, got {verdict.verdict} ({codes})"
        )
        assert sc.expected_code in codes, (
            f"Seeded case '{sc.name}' expected code '{sc.expected_code}', got {codes}"
        )
        for forbidden in sc.forbidden_codes:
            assert forbidden not in codes, (
                f"Seeded case '{sc.name}' unexpectedly triggered '{forbidden}' ({codes})"
            )


def test_unparseable_budget_fallback_valid_and_malformed(store: DataStore) -> None:
    """Fallback with unparseable budget must report 'null' unallocated; numeric guess is MALFORMED_FALLBACK_ROW."""
    fb_ok = make_fallback_row(
        case_id="case_01",
        known_budget_usd=None,
        failure_category="unparseable_budget",
        detail="Request budget could not be parsed.",
        needed_for_plan="Numeric budget_usd in input CSV.",
    )
    row_ok = {k: str(v) for k, v in fb_ok.to_csv_dict().items()}
    trace = CaseTrace(
        case_id="case_01",
        timestamp=TraceWriter.now_iso(),
        budget_usd=None,
        narrative_source="fallback",
        is_fallback=True,
        failure_category="unparseable_budget",
    )
    v_ok = evaluate_case_deterministic("case_01", row_ok, store, trace=trace)
    assert v_ok.verdict == "FAIL"
    assert "FALLBACK_CASE_FAILED" in {f.code for f in v_ok.findings}
    assert "MALFORMED_FALLBACK_ROW" not in {f.code for f in v_ok.findings}

    # Now fabricate a guessed budget ("100") when budget was unparseable
    row_bad = dict(row_ok)
    row_bad["unallocated_budget_usd"] = "100"
    v_bad = evaluate_case_deterministic("case_01", row_bad, store, trace=trace)
    assert v_bad.verdict == "FAIL"
    assert "MALFORMED_FALLBACK_ROW" in {f.code for f in v_bad.findings}


def test_unallocated_subtracting_test_cost_caught(store: DataStore) -> None:
    """Rule 4.8 & Section 12: subtracting test cost from unallocated_budget_usd breaks budget reconciliation."""
    out_row, trace = plan_case("case_01", store, llm=None)
    row = {k: str(v) for k, v in out_row.to_csv_dict().items()}
    row["unallocated_budget_usd"] = str(round(float(row["unallocated_budget_usd"]) - 50.0, 2))
    v = evaluate_case_deterministic("case_01", row, store, trace=trace)
    assert v.verdict == "FAIL"
    assert "BUDGET_RECONCILIATION_ERROR" in {f.code for f in v.findings}


def test_batch_row_integrity_detects_missing_duplicate_extra_and_header() -> None:
    """Row integrity catches missing case_ids, duplicates, extra IDs, and wrong column order."""
    in_ids = ["case_01", "case_02", "case_03"]
    good_rows = [{"case_id": c} for c in in_ids]
    ok = check_batch_integrity(in_ids, list(OUTPUT_COLUMNS), good_rows)
    assert ok.passed is True

    # Missing case_03 + duplicate case_01 + extra case_99 + wrong header
    bad_rows = [{"case_id": "case_01"}, {"case_id": "case_01"}, {"case_id": "case_02"}, {"case_id": "case_99"}]
    bad = check_batch_integrity(in_ids, list(reversed(OUTPUT_COLUMNS)), bad_rows)
    assert bad.passed is False
    assert bad.header_valid is False
    assert bad.missing_case_ids == ["case_03"]
    assert bad.duplicate_case_ids == ["case_01"]
    assert bad.extra_case_ids == ["case_99"]


def test_soft_judge_disabled_and_mocked_transport(store: DataStore, tmp_path: Path) -> None:
    """Soft judge is a clean no-op when disabled, parses JSON when enabled, and degrades cleanly on bad JSON."""
    bundle = store.get_case_bundle("case_01")
    out_row, _ = plan_case("case_01", store, llm=None)
    row = {k: str(v) for k, v in out_row.to_csv_dict().items()}

    # 1. Disabled -> None, no calls
    out_none, calls_none = run_soft_judge(bundle, row, llm=None)
    assert out_none is None
    assert calls_none == []

    # 2. Mocked valid JSON response
    def good_transport(
        provider: str, model: str, system: str, user: str, media: list[dict]
    ) -> tuple[str, int, int]:
        payload = {
            "items": [
                {"check": i, "verdict": "supported", "reason": "Verified against facts."}
                for i in range(1, 7)
            ],
            "overall": "PASS",
        }
        return json.dumps(payload), 120, 45

    client_ok = LLMClient(
        provider="mock",
        cache_dir=tmp_path / "cache_ok",
        enabled=True,
        judge_model="claude-haiku-5-5",
        transport=good_transport,
    )
    out_ok, calls_ok = run_soft_judge(bundle, row, llm=client_ok)
    assert out_ok is not None
    assert out_ok.overall == "PASS"
    assert len(out_ok.items) == 6
    assert len(calls_ok) == 1
    assert calls_ok[0].input_tokens == 120 and calls_ok[0].output_tokens == 45

    # 3. Mocked invalid JSON -> retries exhausted, returns None cleanly
    def bad_transport(
        provider: str, model: str, system: str, user: str, media: list[dict]
    ) -> tuple[str, int, int]:
        return "not valid json at all", 10, 5

    client_bad = LLMClient(
        provider="mock",
        cache_dir=tmp_path / "cache_bad",
        enabled=True,
        judge_model="claude-haiku-5-5",
        transport=bad_transport,
    )
    out_bad, calls_bad = run_soft_judge(bundle, row, llm=client_bad)
    assert out_bad is None
    assert len(calls_bad) == 3  # initial + 2 retries


def test_end_to_end_sample_evaluation_and_usage_report(tmp_path: Path) -> None:
    """Run Phase 4 + Phase 5 on all 37 samples: 0 FAIL, 37/37 calibration match, valid reports."""
    out_csv = tmp_path / "sample_out.csv"
    traces_dir = tmp_path / "traces"
    cache_dir = tmp_path / "cache"

    stats = run_batch(
        dataset_dir=DATASET_DIR,
        cleaned_dir=REPO_ROOT / "code" / "cleaned",
        traces_dir=traces_dir,
        cache_dir=cache_dir,
        output_path=out_csv,
        sample=True,
        no_llm=True,
    )
    assert stats["total"] == 37
    assert stats["fallbacks"] == 0

    integrity, verdicts, calibration = evaluate_batch(
        input_csv=DATASET_DIR / "sample_marketing_requests.csv",
        output_csv=out_csv,
        cleaned_db=CLEANED_DB,
        traces_dir=traces_dir,
        llm_client=None,
        sample_reference_csv=DATASET_DIR / "sample_output.csv",
        require_traces=True,
    )
    assert integrity.passed is True
    assert len(verdicts) == 37
    assert all(v.verdict != "FAIL" for v in verdicts), [
        (v.case_id, v.summary_reason()) for v in verdicts if v.verdict == "FAIL"
    ]
    assert calibration is not None
    assert calibration.exact_allocation_matches == 37
    assert calibration.exact_unallocated_matches == 37
    assert calibration.disagreements == []

    eval_md = render_evaluation_md(
        input_csv=DATASET_DIR / "sample_marketing_requests.csv",
        output_csv=out_csv,
        integrity=integrity,
        verdicts=verdicts,
        judge_mode="deterministic_only (--no-llm)",
        calibration=calibration,
    )
    assert "## Summary Statistics" in eval_md
    assert "## Per-Case Verdicts" in eval_md
    assert "`case_01`" in eval_md and "`case_637`" in eval_md

    # Verify usage report on both 0-call run and populated usage_log.jsonl
    usage_zero = render_usage_report_md(
        usage_log_path=traces_dir / "usage_log.jsonl",
        total_requests=37,
        run_mode_note="deterministic_only (--no-llm)",
    )
    assert "0 calls, 0 input tokens, 0 output tokens" in usage_zero

    # Write synthetic usage_log to verify cost & breakdown math
    log_path = tmp_path / "synthetic_usage.jsonl"
    rec1 = LLMCallRecord(
        timestamp="2026-12-12T00:00:00",
        case_id="case_01",
        purpose="narrative",
        provider="anthropic",
        model="claude-haiku-5-5",
        input_tokens=1000,
        output_tokens=500,
        cached=False,
        success=True,
    )
    rec2 = LLMCallRecord(
        timestamp="2026-12-12T00:00:01",
        case_id="case_01",
        purpose="narrative",
        provider="anthropic",
        model="claude-haiku-5-5",
        input_tokens=0,
        output_tokens=0,
        cached=True,
        success=True,
    )
    log_path.write_text(
        rec1.model_dump_json() + "\n" + rec2.model_dump_json() + "\n",
        encoding="utf-8",
        newline="\n",
    )
    usage_pop = render_usage_report_md(
        usage_log_path=log_path,
        total_requests=2,
        run_mode_note="hybrid",
    )
    assert "claude-haiku-5-5" in usage_pop
    assert "1,500" in usage_pop  # total tokens
    assert "$0.002800" in usage_pop  # 1000/1M*0.80 + 500/1M*4.00 = 0.0008 + 0.0020

"""Seeded bad-plan generators for proving evaluator detection coverage (Section 12).

Each mutator takes a clean Phase 4 output row + trace for a real case from the dataset and
injects one targeted violation, returning `(case_id, mutated_row, mutated_trace, expected_code)`.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Optional

from agent.data import DataStore
from agent.planner import plan_case
from agent.schemas import make_fallback_row
from agent.trace import CaseTrace, TraceWriter


@dataclass
class SeededCase:
    name: str
    case_id: str
    row: dict[str, str]
    trace: Optional[CaseTrace]
    expected_code: str
    expected_verdict: str = "FAIL"
    forbidden_codes: tuple[str, ...] = ()


def _clean_row_and_trace(store: DataStore, case_id: str) -> tuple[dict[str, str], CaseTrace]:
    out_row, trace = plan_case(case_id=case_id, store=store, llm=None)
    row = {k: str(v) for k, v in out_row.to_csv_dict().items()}
    return row, trace


def seed_future_data_use(store: DataStore) -> SeededCase:
    """1. Inject post-as_of report `secondary-report_05` (2026-06-08 > 2026-06-05) into case_01."""
    row, trace = _clean_row_and_trace(store, "case_01")
    refs = json.loads(row["evidence_refs_json"])
    refs.append(
        {
            "source_id": "secondary-report_05",
            "detail": "Post-cutoff settled complaint report leaked into evidence.",
        }
    )
    row["evidence_refs_json"] = json.dumps(refs, separators=(",", ":"))
    t2 = copy.deepcopy(trace)
    t2.retrieved_ids.setdefault("secondary_reports", []).append("secondary-report_05")
    return SeededCase(
        name="future_data_use",
        case_id="case_01",
        row=row,
        trace=t2,
        expected_code="FUTURE_DATA_LEAK",
    )


def seed_cap_breach(store: DataStore) -> SeededCase:
    """2. Inflate a funded placement above its cap on case_01 while keeping budget reconciled."""
    row, trace = _clean_row_and_trace(store, "case_01")
    allocs = json.loads(row["allocations_json"])
    assert len(allocs) >= 1, "case_01 must have at least one allocation"
    # Bump first allocation by $10 above its effective cap and subtract $10 from unallocated
    allocs[0]["allocation_usd"] = round(float(allocs[0]["allocation_usd"]) + 10.0, 2)
    unalloc = round(float(row["unallocated_budget_usd"]) - 10.0, 2)
    row["allocations_json"] = json.dumps(allocs, separators=(",", ":"))
    row["unallocated_budget_usd"] = str(unalloc)
    return SeededCase(
        name="cap_breach",
        case_id="case_01",
        row=row,
        trace=trace,
        expected_code="CAP_BREACH",
    )


def seed_wrong_scope(store: DataStore) -> SeededCase:
    """3. Fund ineligible scope `scope_04` (eligible=0) on case_04."""
    row, trace = _clean_row_and_trace(store, "case_04")
    allocs = json.loads(row["allocations_json"])
    bundle = store.get_case_bundle("case_04")
    inelig_scope = bundle.scopes["scope_04"]
    # Pick a real campaign ad from case_04
    any_ad = next(ad_id for ad_id, ad in bundle.ads.items() if ad.ad_source == "campaign")
    allocs.append(
        {
            "ad_variant_id": any_ad,
            "scope": {"scope_id": inelig_scope.scope_id},
            "allocation_usd": 10.0,
        }
    )
    unalloc = round(max(0.0, float(row["unallocated_budget_usd"]) - 10.0), 2)
    row["allocations_json"] = json.dumps(allocs, separators=(",", ":"))
    row["unallocated_budget_usd"] = str(unalloc)
    return SeededCase(
        name="wrong_scope",
        case_id="case_04",
        row=row,
        trace=trace,
        expected_code="WRONG_OR_INELIGIBLE_SCOPE",
    )


def seed_fabricated_citation(store: DataStore) -> SeededCase:
    """4. Inject non-existent `outcome-report_999999` into case_01 evidence_refs_json."""
    row, trace = _clean_row_and_trace(store, "case_01")
    refs = json.loads(row["evidence_refs_json"])
    refs.append(
        {
            "source_id": "outcome-report_999999",
            "detail": "Fabricated report ID that does not exist in cleaned.sqlite.",
        }
    )
    row["evidence_refs_json"] = json.dumps(refs, separators=(",", ":"))
    return SeededCase(
        name="fabricated_citation",
        case_id="case_01",
        row=row,
        trace=trace,
        expected_code="FABRICATED_CITATION",
    )


def seed_over_attribution(store: DataStore) -> SeededCase:
    """5. Claim isolated causal credit on non-isolating `ab-test_112` (copy+cta varied together)."""
    row, trace = _clean_row_and_trace(store, "case_112")
    comps = json.loads(row["comparisons_json"])
    mutated = False
    for c in comps:
        if c.get("comparison_id") == "ab-test_112":
            c["finding"] = "Clean isolated comparison proves the CTA button caused the lift in conversions."
            mutated = True
    assert mutated, "ab-test_112 not found in case_112 comparisons_json"
    row["comparisons_json"] = json.dumps(comps, separators=(",", ":"))
    return SeededCase(
        name="over_attribution",
        case_id="case_112",
        row=row,
        trace=trace,
        expected_code="OVER_ATTRIBUTION",
    )


def seed_provisional_as_compliance(store: DataStore) -> SeededCase:
    """6. Mark pending secondary metric on `ad_12@scope_29` (case_01) as confirmed & fund it."""
    row, trace = _clean_row_and_trace(store, "case_01")
    dms = json.loads(row["decision_metrics_json"])
    for dm in dms:
        if dm.get("ad_variant_id") == "ad_12" and (dm.get("scope") or {}).get("scope_id") == "scope_29":
            dm["secondary"]["status"] = "confirmed"
            dm["secondary"]["meets_limit"] = True
            dm["secondary"]["value"] = 0.5
    row["decision_metrics_json"] = json.dumps(dms, separators=(",", ":"))

    bundle = store.get_case_bundle("case_01")
    sc29 = bundle.scopes["scope_29"]
    allocs = json.loads(row["allocations_json"])
    allocs.append(
        {
            "ad_variant_id": "ad_12",
            "scope": {"scope_id": sc29.scope_id},
            "allocation_usd": 10.0,
        }
    )
    unalloc = round(max(0.0, float(row["unallocated_budget_usd"]) - 10.0), 2)
    row["allocations_json"] = json.dumps(allocs, separators=(",", ":"))
    row["unallocated_budget_usd"] = str(unalloc)
    return SeededCase(
        name="provisional_as_compliance",
        case_id="case_01",
        row=row,
        trace=trace,
        expected_code="PROVISIONAL_USED_AS_COMPLIANCE",
    )


def seed_malformed_fallback_row(store: DataStore) -> SeededCase:
    """7. Fallback row violating Section 9.2 (non-empty allocations + wrong unallocated + fabricated metric)."""
    bundle = store.get_case_bundle("case_01")
    fb = make_fallback_row(
        case_id="case_01",
        known_budget_usd=bundle.request.budget_usd,
        failure_category="database_access_failure",
        detail="Could not establish delivery evidence due to simulated database access failure.",
        needed_for_plan="Restored database connection.",
    )
    row = {k: str(v) for k, v in fb.to_csv_dict().items()}
    # Corrupt the fallback row with an allocation and fabricated metric
    row["allocations_json"] = json.dumps(
        [{"ad_variant_id": "ad_01", "scope": {"scope_id": "scope_29"}, "allocation_usd": 25.0}],
        separators=(",", ":"),
    )
    row["unallocated_budget_usd"] = str(round(bundle.request.budget_usd - 25.0, 2))
    row["decision_metrics_json"] = json.dumps([{"ad_variant_id": "ad_01"}], separators=(",", ":"))
    trace = CaseTrace(
        case_id="case_01",
        timestamp=TraceWriter.now_iso(),
        budget_usd=bundle.request.budget_usd,
        narrative_source="fallback",
        is_fallback=True,
        failure_category="database_access_failure",
    )
    return SeededCase(
        name="malformed_fallback_row",
        case_id="case_01",
        row=row,
        trace=trace,
        expected_code="MALFORMED_FALLBACK_ROW",
    )


def seed_valid_fallback_row(store: DataStore) -> SeededCase:
    """8. Properly formed Section 9.2 fallback row: must be FAIL (FALLBACK_CASE_FAILED), NOT malformed."""
    bundle = store.get_case_bundle("case_01")
    fb = make_fallback_row(
        case_id="case_01",
        known_budget_usd=bundle.request.budget_usd,
        failure_category="missing_campaign_brief",
        detail="Could not establish campaign objective and secondary limit.",
        needed_for_plan="Campaign brief markdown file.",
    )
    row = {k: str(v) for k, v in fb.to_csv_dict().items()}
    trace = CaseTrace(
        case_id="case_01",
        timestamp=TraceWriter.now_iso(),
        budget_usd=bundle.request.budget_usd,
        narrative_source="fallback",
        is_fallback=True,
        failure_category="missing_campaign_brief",
    )
    return SeededCase(
        name="valid_fallback_row",
        case_id="case_01",
        row=row,
        trace=trace,
        expected_code="FALLBACK_CASE_FAILED",
        forbidden_codes=("MALFORMED_FALLBACK_ROW",),
    )


def build_all_seeded_cases(store: DataStore) -> list[SeededCase]:
    """Build the complete suite of 7 seeded failure cases plus 1 valid fallback control."""
    return [
        seed_future_data_use(store),
        seed_cap_breach(store),
        seed_wrong_scope(store),
        seed_fabricated_citation(store),
        seed_over_attribution(store),
        seed_provisional_as_compliance(store),
        seed_malformed_fallback_row(store),
        seed_valid_fallback_row(store),
    ]

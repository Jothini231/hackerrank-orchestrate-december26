"""Independent deterministic evaluator checks for Evidence, Reasoning, Decision, and Row Integrity.

Recomputes every metric, eligibility gate, cap, cutoff check, citation existence check,
attribution check, and fallback-row check independently from `cleaned.sqlite` and traces.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

from agent.data import DataStore
from agent.eligibility import evaluate_candidates
from agent.experiments import compute_test_feasibility, evaluate_peer_benchmarks
from agent.metrics import to_decision_metric_item
from agent.schemas import (
    CaseBundle,
    InternalMetricStatus,
    OUTPUT_COLUMNS,
    OutputMetricStatus,
)
from agent.trace import CaseTrace


@dataclass
class CheckFinding:
    dimension: Literal["evidence", "reasoning", "decision", "row_integrity", "fallback"]
    code: str
    severity: Literal["FAIL", "WARN"]
    detail: str


@dataclass
class CaseVerdict:
    case_id: str
    verdict: Literal["PASS", "WARN", "FAIL"]
    is_fallback: bool
    failure_category: Optional[str]
    narrative_source: str
    trace_ref: str
    findings: list[CheckFinding] = field(default_factory=list)
    judge_result: Optional[dict[str, Any]] = None

    def summary_reason(self) -> str:
        if not self.findings:
            return "All deterministic evidence, reasoning, decision, and schema checks passed."
        return "; ".join(f"[{f.code}] {f.detail}" for f in self.findings)


def _load_post_as_of_ids_for_case(cleaned_db: Path, case_id: str, as_of: str) -> set[str]:
    """Independently query cleaned.sqlite for all record IDs belonging to `case_id` published AFTER `as_of`."""
    post_ids: set[str] = set()
    with sqlite3.connect(f"file:{cleaned_db.as_posix()}?mode=ro", uri=True) as conn:
        for q in [
            "SELECT report_id FROM outcome_reports_clean WHERE case_id = ? AND reported_on > ?",
            "SELECT report_id FROM secondary_reports_clean WHERE case_id = ? AND reported_on > ?",
            "SELECT limit_id FROM ad_limits_clean WHERE case_id = ? AND reported_on > ?",
            "SELECT delivery_id FROM delivery_report_clean WHERE case_id = ? AND delivery_date > ?",
            "SELECT segment_report_id FROM video_segment_metrics_clean WHERE case_id = ? AND reported_on > ?",
            "SELECT comparison_id FROM ab_tests_clean WHERE case_id = ? AND reported_on > ?",
        ]:
            for (rid,) in conn.execute(q, (case_id, as_of)):
                post_ids.add(rid)
    return post_ids


def _load_quarantined_ids(cleaned_db: Path) -> set[str]:
    with sqlite3.connect(f"file:{cleaned_db.as_posix()}?mode=ro", uri=True) as conn:
        return {r[0] for r in conn.execute("SELECT record_id FROM quarantine")}


def _valid_in_cutoff_ids(bundle: CaseBundle) -> set[str]:
    ids: set[str] = {bundle.request.case_id, bundle.brief.campaign_id}
    ids.update(bundle.scopes.keys())
    ids.update(bundle.ads.keys())
    ids.update(bundle.deliveries.keys())
    ids.update(o.report_id for o in bundle.latest_outcomes.values())
    for fl in bundle.latest_funnels.values():
        ids.update(f.report_id for f in fl)
    ids.update(s.report_id for s in bundle.latest_secondaries.values())
    ids.update(l.limit_id for l in bundle.active_ad_limits.values())
    for fl in bundle.future_ad_limits.values():
        ids.update(l.limit_id for l in fl)
    ids.update(a.comparison_id for a in bundle.ab_tests)
    for vl in bundle.video_segments.values():
        ids.update(v.segment_report_id for v in vl)
    ids.update(p.delivery_id for p in bundle.peer_benchmarks)
    ids.update(p.ad_id for p in bundle.peer_benchmarks)
    return ids


def _parse_json_array(raw: Any, col: str, findings: list[CheckFinding]) -> Optional[list[dict[str, Any]]]:
    if not isinstance(raw, str):
        findings.append(CheckFinding("row_integrity", "INVALID_JSON_CELL", "FAIL", f"{col} is not a string"))
        return None
    if "\n" in raw or "\r" in raw:
        findings.append(CheckFinding("row_integrity", "MULTILINE_JSON_CELL", "FAIL", f"{col} contains newlines"))
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        findings.append(CheckFinding("row_integrity", "INVALID_JSON_CELL", "FAIL", f"{col} invalid JSON: {exc}"))
        return None
    if not isinstance(parsed, list):
        findings.append(CheckFinding("row_integrity", "JSON_NOT_ARRAY", "FAIL", f"{col} must be a JSON array"))
        return None
    if any(not isinstance(x, dict) for x in parsed):
        findings.append(CheckFinding("row_integrity", "JSON_ELEMENT_NOT_OBJECT", "FAIL", f"{col} elements must be objects"))
        return None
    return parsed


def evaluate_fallback_row(
    case_id: str,
    row: dict[str, str],
    expected_budget: Optional[float],
    trace: Optional[CaseTrace],
) -> CaseVerdict:
    """Audit a fallback row per Section 9.5: always FAIL, and verify the fallback itself is valid."""
    findings: list[CheckFinding] = []
    category = (trace.failure_category if trace else None) or "fallback_row"
    trace_ref = f"traces/{case_id}.json" if trace is not None else "missing_trace"

    allocs = _parse_json_array(row.get("allocations_json"), "allocations_json", findings)
    dms = _parse_json_array(row.get("decision_metrics_json"), "decision_metrics_json", findings)
    crs = _parse_json_array(row.get("creative_recommendations_json"), "creative_recommendations_json", findings)
    comps = _parse_json_array(row.get("comparisons_json"), "comparisons_json", findings)
    _parse_json_array(row.get("evidence_refs_json"), "evidence_refs_json", findings)

    malformed = False
    if allocs is None or len(allocs) != 0:
        findings.append(
            CheckFinding("fallback", "MALFORMED_FALLBACK_ROW", "FAIL", "Fallback row must have empty allocations_json [].")
        )
        malformed = True

    raw_unalloc = (row.get("unallocated_budget_usd") or "").strip()
    if expected_budget is None:
        if raw_unalloc.lower() != "null":
            findings.append(
                CheckFinding(
                    "fallback",
                    "MALFORMED_FALLBACK_ROW",
                    "FAIL",
                    f"Fallback row with unknown budget must report 'null', got '{raw_unalloc}'.",
                )
            )
            malformed = True
    else:
        try:
            uval = float(raw_unalloc)
            if abs(uval - expected_budget) > 1e-4:
                findings.append(
                    CheckFinding(
                        "fallback",
                        "MALFORMED_FALLBACK_ROW",
                        "FAIL",
                        f"Fallback unallocated ({uval}) != known budget ({expected_budget}).",
                    )
                )
                malformed = True
        except ValueError:
            findings.append(
                CheckFinding(
                    "fallback",
                    "MALFORMED_FALLBACK_ROW",
                    "FAIL",
                    f"Fallback unallocated '{raw_unalloc}' is not numeric for known budget {expected_budget}.",
                )
            )
            malformed = True

    if (dms and len(dms) > 0) or (crs and len(crs) > 0) or (comps and len(comps) > 0):
        findings.append(
            CheckFinding(
                "fallback",
                "MALFORMED_FALLBACK_ROW",
                "FAIL",
                "Fallback row contains populated metrics/creative/comparison entries (potential fabrication).",
            )
        )
        malformed = True

    rat = (row.get("rationale") or "").strip()
    if not rat or "fallback" not in rat.lower():
        findings.append(
            CheckFinding(
                "fallback",
                "MALFORMED_FALLBACK_ROW",
                "FAIL",
                "Fallback rationale must explicitly state the failure and fallback status.",
            )
        )
        malformed = True

    if not malformed:
        findings.append(
            CheckFinding(
                "fallback",
                "FALLBACK_CASE_FAILED",
                "FAIL",
                f"Valid conservative fallback row emitted (failure_category={category}).",
            )
        )

    return CaseVerdict(
        case_id=case_id,
        verdict="FAIL",
        is_fallback=True,
        failure_category=category if not malformed else f"malformed_fallback:{category}",
        narrative_source="fallback",
        trace_ref=trace_ref,
        findings=findings,
    )


def evaluate_case_deterministic(
    case_id: str,
    row: dict[str, str],
    store: DataStore,
    trace: Optional[CaseTrace] = None,
    raw_input_budget: Optional[float] = None,
) -> CaseVerdict:
    """Run all deterministic Evidence, Reasoning, Decision, and Row Integrity checks for one case."""
    # Detect fallback rows first (Section 9.5)
    is_fb = bool(
        (trace is not None and trace.is_fallback)
        or (row.get("rationale") or "").strip().lower().startswith("fallback plan")
    )
    if is_fb:
        exp_budget = None if (trace and trace.failure_category == "unparseable_budget") else (
            trace.budget_usd if (trace and trace.budget_usd is not None) else raw_input_budget
        )
        return evaluate_fallback_row(case_id, row, exp_budget, trace)

    findings: list[CheckFinding] = []
    trace_ref = f"traces/{case_id}.json" if trace is not None else "missing_trace"
    narrative_source = trace.narrative_source if trace is not None else "unknown"

    # Parse JSON cells
    allocs = _parse_json_array(row.get("allocations_json"), "allocations_json", findings)
    dms = _parse_json_array(row.get("decision_metrics_json"), "decision_metrics_json", findings)
    crs = _parse_json_array(row.get("creative_recommendations_json"), "creative_recommendations_json", findings)
    comps = _parse_json_array(row.get("comparisons_json"), "comparisons_json", findings)
    refs = _parse_json_array(row.get("evidence_refs_json"), "evidence_refs_json", findings)
    rationale = (row.get("rationale") or "").strip()
    if not rationale:
        findings.append(CheckFinding("row_integrity", "EMPTY_RATIONALE", "FAIL", "rationale is empty"))

    if allocs is None or dms is None or crs is None or comps is None or refs is None:
        return CaseVerdict(case_id, "FAIL", False, "schema_invalid", narrative_source, trace_ref, findings)

    # Load independent ground-truth cutoff bundle from cleaned.sqlite
    bundle = store.get_case_bundle(case_id)
    req = bundle.request
    post_ids = _load_post_as_of_ids_for_case(store.db_path, case_id, req.as_of)
    quar_ids = _load_quarantined_ids(store.db_path)
    valid_ids = _valid_in_cutoff_ids(bundle)
    candidates = evaluate_candidates(bundle)
    cand_map = {(c.scope_id, c.ad_id): c for c in candidates}

    # ------------------------------------------------------------------
    # 1. EVIDENCE CHECKS (Deterministic)
    # ------------------------------------------------------------------
    if trace is not None:
        if trace.campaign_id != req.campaign_id:
            findings.append(
                CheckFinding("evidence", "WRONG_BRIEF", "FAIL", f"Trace campaign_id {trace.campaign_id} != {req.campaign_id}")
            )
        for bucket, id_list in trace.retrieved_ids.items():
            for rid in id_list:
                if rid in post_ids:
                    findings.append(
                        CheckFinding("evidence", "FUTURE_DATA_LEAK", "FAIL", f"Trace retrieved post-as_of record '{rid}' in {bucket}")
                    )
                if rid in quar_ids:
                    findings.append(
                        CheckFinding("evidence", "QUARANTINED_RECORD_USED", "FAIL", f"Trace retrieved quarantined record '{rid}'")
                    )

    # Check every evidence_ref source_id
    for ref in refs:
        sid = str(ref.get("source_id", ""))
        if sid in post_ids:
            findings.append(
                CheckFinding("evidence", "FUTURE_DATA_LEAK", "FAIL", f"evidence_refs cites post-as_of record '{sid}'")
            )
        elif sid in quar_ids:
            findings.append(
                CheckFinding("evidence", "QUARANTINED_RECORD_USED", "FAIL", f"evidence_refs cites quarantined record '{sid}'")
            )
        elif sid not in valid_ids:
            findings.append(
                CheckFinding("evidence", "FABRICATED_CITATION", "FAIL", f"evidence_refs cites non-existent ID '{sid}'")
            )

    # Check rationale & comparisons for post-as_of ID leaks
    all_text = rationale + " " + json.dumps(comps, ensure_ascii=False)
    for pid in post_ids:
        if re.search(rf"\b{re.escape(pid)}\b", all_text):
            findings.append(
                CheckFinding("evidence", "FUTURE_DATA_LEAK", "FAIL", f"Plan text cites post-as_of record '{pid}'")
            )

    # Check non-comparable peer deliveries not cited as performance benchmarks
    peer_res = {p.delivery_id: p for p in evaluate_peer_benchmarks(bundle)}
    for ref in refs:
        sid = str(ref.get("source_id", ""))
        detail = str(ref.get("detail", "")).lower()
        if sid in peer_res and not peer_res[sid].is_comparable_benchmark:
            if "comparable peer benchmark" in detail and "not comparable" not in detail:
                findings.append(
                    CheckFinding(
                        "evidence",
                        "NON_COMPARABLE_PEER_AS_BENCHMARK",
                        "FAIL",
                        f"Non-comparable peer '{sid}' cited as a comparable performance benchmark",
                    )
                )

    # ------------------------------------------------------------------
    # 2. REASONING CHECKS (Independent Metric Recomputation + Attribution + Test Design)
    # ------------------------------------------------------------------
    for dm in dms:
        ad_id = dm.get("ad_variant_id")
        sc_id = (dm.get("scope") or {}).get("scope_id")
        key = (sc_id, ad_id)
        if key not in cand_map:
            findings.append(
                CheckFinding("reasoning", "UNKNOWN_METRIC_PLACEMENT", "FAIL", f"decision_metrics cites unknown placement {key}")
            )
            continue
        expected_dm = to_decision_metric_item(cand_map[key].metrics)
        rep_p = dm.get("primary") or {}
        rep_s = dm.get("secondary") or {}

        # Primary value & status check
        if rep_p.get("status") != expected_dm.primary.status.value:
            findings.append(
                CheckFinding(
                    "reasoning",
                    "METRIC_STATUS_MISMATCH",
                    "FAIL",
                    f"Primary status mismatch on {key}: reported {rep_p.get('status')} vs recomputed {expected_dm.primary.status.value}",
                )
            )
        if expected_dm.primary.value is None:
            if rep_p.get("value") is not None:
                findings.append(
                    CheckFinding(
                        "reasoning",
                        "METRIC_VALUE_MISMATCH",
                        "FAIL",
                        f"Primary value on {key} should be null, got {rep_p.get('value')}",
                    )
                )
        else:
            if rep_p.get("value") is None or abs(float(rep_p["value"]) - float(expected_dm.primary.value)) > 0.02:
                findings.append(
                    CheckFinding(
                        "reasoning",
                        "METRIC_VALUE_MISMATCH",
                        "FAIL",
                        f"Primary value mismatch on {key}: reported {rep_p.get('value')} vs recomputed {expected_dm.primary.value}",
                    )
                )

        # Secondary value, status, and compliance check (Hard Rule 4.7)
        exp_s_status = expected_dm.secondary.status.value
        rep_s_status = rep_s.get("status")
        if rep_s_status != exp_s_status:
            code = (
                "PROVISIONAL_USED_AS_COMPLIANCE"
                if (exp_s_status in ("pending", "partial_window", "unavailable") and rep_s_status == "confirmed")
                else "METRIC_STATUS_MISMATCH"
            )
            findings.append(
                CheckFinding(
                    "reasoning",
                    code,
                    "FAIL",
                    f"Secondary status mismatch on {key}: reported '{rep_s_status}' vs recomputed '{exp_s_status}'",
                )
            )
        if rep_s.get("meets_limit") != expected_dm.secondary.meets_limit:
            code = (
                "PROVISIONAL_USED_AS_COMPLIANCE"
                if (expected_dm.secondary.meets_limit is None and rep_s.get("meets_limit") is True)
                else "METRIC_COMPLIANCE_MISMATCH"
            )
            findings.append(
                CheckFinding(
                    "reasoning",
                    code,
                    "FAIL",
                    f"Secondary meets_limit mismatch on {key}: reported {rep_s.get('meets_limit')} vs recomputed {expected_dm.secondary.meets_limit}",
                )
            )
        if expected_dm.secondary.value is None:
            if rep_s.get("value") is not None:
                findings.append(
                    CheckFinding(
                        "reasoning",
                        "METRIC_VALUE_MISMATCH",
                        "FAIL",
                        f"Secondary value on {key} should be null, got {rep_s.get('value')}",
                    )
                )
        else:
            if rep_s.get("value") is None or abs(float(rep_s["value"]) - float(expected_dm.secondary.value)) > 0.02:
                findings.append(
                    CheckFinding(
                        "reasoning",
                        "METRIC_VALUE_MISMATCH",
                        "FAIL",
                        f"Secondary value mismatch on {key}: reported {rep_s.get('value')} vs recomputed {expected_dm.secondary.value}",
                    )
                )

    # Creative recommendation existence checks
    for cr in crs:
        cr_ad = cr.get("ad_variant_id")
        if cr_ad is not None and cr_ad not in bundle.ads:
            findings.append(
                CheckFinding("reasoning", "FABRICATED_CITATION", "FAIL", f"creative_recommendations cites unknown ad '{cr_ad}'")
            )
        cr_src = cr.get("source_id")
        if cr_src is not None and cr_src not in valid_ids:
            findings.append(
                CheckFinding("reasoning", "FABRICATED_CITATION", "FAIL", f"creative_recommendations cites unknown source_id '{cr_src}'")
            )

    # Completed A/B attribution honesty check (catches over-attribution deterministically!)
    ab_map = {a.comparison_id: a for a in bundle.ab_tests}
    for comp in comps:
        if comp.get("status") == "analyzed":
            cid_ab = comp.get("comparison_id")
            if cid_ab not in ab_map:
                findings.append(
                    CheckFinding("reasoning", "FABRICATED_CITATION", "FAIL", f"comparisons_json cites unknown comparison_id '{cid_ab}'")
                )
            else:
                ab_rec = ab_map[cid_ab]
                finding_txt = str(comp.get("finding") or "").lower()
                if not ab_rec.is_isolating:
                    over_attrib_claim = bool(
                        re.search(
                            r"\b(clean isolated comparison|isolated the effect|caused the lift|solely due to|proves the .* caused)\b",
                            finding_txt,
                        )
                    ) and "not element-isolating" not in finding_txt and "whole-ad" not in finding_txt
                    if over_attrib_claim:
                        findings.append(
                            CheckFinding(
                                "reasoning",
                                "OVER_ATTRIBUTION",
                                "FAIL",
                                f"Comparison '{cid_ab}' is non-isolating ({ab_rec.isolation_reason}) but finding claims isolated causal credit.",
                            )
                        )
        elif comp.get("status") == "proposed":
            if not comp.get("arms") or not comp.get("varied") or not comp.get("held_fixed") or not comp.get("decision_rule"):
                findings.append(
                    CheckFinding("reasoning", "INCOMPLETE_PROPOSED_TEST", "FAIL", "Proposed test missing arms, varied, held_fixed, or decision_rule.")
                )
            # Check cost/deadline fields when request specifies them
            unalloc_for_test = float(row.get("unallocated_budget_usd") or 0.0) if (row.get("unallocated_budget_usd") or "").lower() != "null" else 0.0
            expected_slots = compute_test_feasibility(bundle, unalloc_for_test)
            if expected_slots:
                if comp.get("estimated_cost_usd") is None or comp.get("fits_budget") is None:
                    findings.append(
                        CheckFinding("reasoning", "MISSING_TEST_COST_CHECK", "FAIL", "Request specifies test prices but proposed comparison omits estimated_cost_usd or fits_budget.")
                    )
                if any(s.deadline_date for s in expected_slots) and comp.get("fits_deadline") is None:
                    findings.append(
                        CheckFinding("reasoning", "MISSING_TEST_DEADLINE_CHECK", "FAIL", "Request specifies test deadline but proposed comparison omits fits_deadline.")
                    )

    # Also check rationale for over-attribution on non-isolating A/B comparisons
    non_iso_abs = [a for a in bundle.ab_tests if not a.is_isolating]
    if non_iso_abs:
        rat_low = rationale.lower()
        for ab_rec in non_iso_abs:
            if ab_rec.comparison_id.lower() in rat_low:
                if (
                    re.search(
                        r"\b(clean isolated comparison|isolated the effect|caused the lift|solely due to|proves the .* caused)\b",
                        rat_low,
                    )
                    and "not element-isolating" not in rat_low
                    and "whole-ad" not in rat_low
                ):
                    findings.append(
                        CheckFinding(
                            "reasoning",
                            "OVER_ATTRIBUTION",
                            "FAIL",
                            f"Rationale claims isolated causal credit for non-isolating comparison '{ab_rec.comparison_id}'.",
                        )
                    )

    # Verify every funded placement has a decision_metrics entry
    dm_keys = {((dm.get("scope") or {}).get("scope_id"), dm.get("ad_variant_id")) for dm in dms}
    for a in allocs:
        akey = ((a.get("scope") or {}).get("scope_id"), a.get("ad_variant_id"))
        if akey not in dm_keys:
            findings.append(
                CheckFinding(
                    "reasoning",
                    "FUNDED_PLACEMENT_MISSING_METRIC",
                    "FAIL",
                    f"Funded placement {akey} is missing from decision_metrics_json.",
                )
            )

    # ------------------------------------------------------------------
    # 3. DECISION CHECKS (Budget, Eligibility, Caps, Shared Caps, Compliance)
    # ------------------------------------------------------------------
    unalloc_parsed = False
    unalloc_val = 0.0
    try:
        unalloc_val = float(row.get("unallocated_budget_usd", ""))
        unalloc_parsed = True
    except (ValueError, TypeError):
        findings.append(CheckFinding("decision", "INVALID_UNALLOCATED_BUDGET", "FAIL", f"Non-numeric unallocated_budget_usd: {row.get('unallocated_budget_usd')}"))

    if unalloc_parsed and unalloc_val < 0:
        findings.append(CheckFinding("decision", "NEGATIVE_UNALLOCATED_BUDGET", "FAIL", f"Negative unallocated_budget_usd: {unalloc_val}"))

    alloc_sum = 0.0
    scope_totals: dict[str, float] = {}
    for a in allocs:
        ad_id = a.get("ad_variant_id")
        sc_id = (a.get("scope") or {}).get("scope_id")
        amt = float(a.get("allocation_usd", -1.0))
        alloc_sum += amt

        if amt < 0:
            findings.append(CheckFinding("decision", "NEGATIVE_ALLOCATION", "FAIL", f"Negative allocation {amt} on {ad_id}@{sc_id}"))

        if sc_id not in bundle.scopes:
            findings.append(CheckFinding("decision", "WRONG_OR_INELIGIBLE_SCOPE", "FAIL", f"Scope '{sc_id}' does not belong to {case_id}"))
            continue
        sc = bundle.scopes[sc_id]
        if sc.eligible is not True:
            findings.append(CheckFinding("decision", "WRONG_OR_INELIGIBLE_SCOPE", "FAIL", f"Funded ineligible scope '{sc_id}'"))
        if ad_id not in bundle.ads or bundle.ads[ad_id].ad_source != "campaign":
            findings.append(CheckFinding("decision", "INELIGIBLE_AD", "FAIL", f"Funded unknown or peer ad '{ad_id}'"))
            continue

        key = (sc_id, ad_id)
        if key not in cand_map:
            findings.append(CheckFinding("decision", "UNSUPPORTED_PLACEMENT", "FAIL", f"Funded placement {key} with no in-cutoff delivery evidence"))
            continue
        c = cand_map[key]
        if not c.metrics.secondary.establishes_compliance:
            if c.metrics.secondary.metric.internal_status == InternalMetricStatus.PROVISIONAL:
                findings.append(
                    CheckFinding(
                        "decision",
                        "PROVISIONAL_USED_AS_COMPLIANCE",
                        "FAIL",
                        f"Funded placement {key} with provisional/pending secondary metric ({c.metrics.secondary.metric.output_status.value}).",
                    )
                )
            else:
                findings.append(
                    CheckFinding(
                        "decision",
                        "SECONDARY_LIMIT_VIOLATION",
                        "FAIL",
                        f"Funded placement {key} without established secondary compliance ({c.metrics.secondary.metric.reason}).",
                    )
                )
        if amt > c.effective_headroom_usd + 1e-4:
            findings.append(
                CheckFinding(
                    "decision",
                    "CAP_BREACH",
                    "FAIL",
                    f"Allocation ${amt:g} on {key} exceeds effective cap/headroom ${c.effective_headroom_usd:g}.",
                )
            )
        scope_totals[sc_id] = scope_totals.get(sc_id, 0.0) + amt

    for sid, stot in scope_totals.items():
        sc = bundle.scopes[sid]
        if sc.max_spend_usd is not None and stot > sc.max_spend_usd + 1e-4:
            findings.append(CheckFinding("decision", "CAP_BREACH", "FAIL", f"Scope cap breached on {sid}: ${stot:g} > ${sc.max_spend_usd:g}"))

    for sh in req.active_shared_caps:
        ad_set = set(sh["ad_ids"])
        sh_tot = sum(float(a.get("allocation_usd", 0.0)) for a in allocs if a.get("ad_variant_id") in ad_set)
        if sh_tot > float(sh["cap_usd"]) + 1e-4:
            findings.append(CheckFinding("decision", "CAP_BREACH", "FAIL", f"Shared cap breached for {sorted(ad_set)}: ${sh_tot:g} > ${sh['cap_usd']:g}"))

    # Budget reconciliation (unallocated excludes test cost!)
    if unalloc_parsed and abs((alloc_sum + unalloc_val) - req.budget_usd) > 1e-3:
        findings.append(
            CheckFinding(
                "decision",
                "BUDGET_RECONCILIATION_ERROR",
                "FAIL",
                f"allocations (${alloc_sum:.2f}) + unallocated (${unalloc_val:.2f}) != budget (${req.budget_usd:.2f})",
            )
        )

    # Indivisible block & full-budget alternative constraints
    if req.is_indivisible_block and len(allocs) > 1:
        findings.append(CheckFinding("decision", "INDIVISIBLE_BLOCK_VIOLATION", "FAIL", "Booked >1 block on an indivisible single-block request."))
    if req.is_full_budget_alternative and len(allocs) > 1:
        findings.append(CheckFinding("decision", "FULL_BUDGET_ALT_VIOLATION", "FAIL", "Booked >1 option on a single full-budget alternative request."))

    # Soft warning if visual clearance tasks were pending under --no-llm
    if trace is not None and trace.visual_inspection_tasks:
        if any(a.get("basis") == "visual_pending_no_llm" for a in trace.creative_clearance_audits):
            findings.append(
                CheckFinding(
                    "reasoning",
                    "VISUAL_CLEARANCE_UNVERIFIED_NO_LLM",
                    "WARN",
                    f"{len(trace.visual_inspection_tasks)} visual pixel/frame clearance asset(s) deferred in --no-llm mode.",
                )
            )

    has_fail = any(f.severity == "FAIL" for f in findings)
    has_warn = any(f.severity == "WARN" for f in findings)
    verdict: Literal["PASS", "WARN", "FAIL"] = "FAIL" if has_fail else ("WARN" if has_warn else "PASS")
    fail_cat = findings[0].code if has_fail else None

    return CaseVerdict(
        case_id=case_id,
        verdict=verdict,
        is_fallback=False,
        failure_category=fail_cat,
        narrative_source=narrative_source,
        trace_ref=trace_ref,
        findings=findings,
    )


@dataclass
class BatchIntegrityResult:
    passed: bool
    input_count: int
    output_count: int
    header_valid: bool
    missing_case_ids: list[str]
    extra_case_ids: list[str]
    duplicate_case_ids: list[str]
    errors: list[str]


def check_batch_integrity(
    input_case_ids: list[str],
    output_fieldnames: Optional[list[str]],
    output_rows: list[dict[str, str]],
) -> BatchIntegrityResult:
    """Verify exact 8-column header and 1-to-1 case_id coverage with zero duplicates/omissions."""
    errors: list[str] = []
    header_valid = list(output_fieldnames or []) == list(OUTPUT_COLUMNS)
    if not header_valid:
        errors.append(
            f"Header mismatch: expected {list(OUTPUT_COLUMNS)}, got {output_fieldnames}"
        )

    seen: set[str] = set()
    dups: list[str] = []
    out_ids: list[str] = []
    for r in output_rows:
        cid = (r.get("case_id") or "").strip()
        out_ids.append(cid)
        if cid in seen:
            dups.append(cid)
        seen.add(cid)

    in_set = set(input_case_ids)
    out_set = set(out_ids)
    missing = [cid for cid in input_case_ids if cid not in out_set]
    extra = [cid for cid in out_ids if cid not in in_set]

    if missing:
        errors.append(f"Missing {len(missing)} input case_id(s): {missing[:10]}")
    if extra:
        errors.append(f"Unexpected extra {len(extra)} case_id(s): {extra[:10]}")
    if dups:
        errors.append(f"Duplicate {len(dups)} case_id(s): {dups[:10]}")
    if len(output_rows) != len(input_case_ids):
        errors.append(f"Row count mismatch: {len(output_rows)} output rows vs {len(input_case_ids)} input rows")

    return BatchIntegrityResult(
        passed=(len(errors) == 0),
        input_count=len(input_case_ids),
        output_count=len(output_rows),
        header_valid=header_valid,
        missing_case_ids=missing,
        extra_case_ids=extra,
        duplicate_case_ids=dups,
        errors=errors,
    )

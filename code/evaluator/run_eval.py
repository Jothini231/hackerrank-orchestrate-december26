"""Batch evaluator and usage report generator (Sections 12 & 13).

Runs independent deterministic checks (and optional Appendix C soft LLM judge) over every row
of an output CSV and its per-case traces, writes `evaluation.md` with top summary statistics
and one verdict per `case_id`, optionally calibrates against `dataset/sample_output.csv`, and
generates `usage_report.md` from `usage_log.jsonl`.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

CODE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.cleaning import parse_optional_float
from agent.data import DataStore
from agent.llm import LLMClient
from agent.trace import LLMCallRecord, TraceWriter
from evaluator.checks import (
    BatchIntegrityResult,
    CaseVerdict,
    CheckFinding,
    check_batch_integrity,
    evaluate_case_deterministic,
)
from evaluator.judge import run_soft_judge

# Reference pricing assumptions (USD per 1M tokens) — stated explicitly in usage_report.md.
# Update here if provider pricing changes; actual usage_log records provider + model + exact tokens.
DEFAULT_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (3.00, 15.00),
    "claude-haiku-5-5": (0.80, 4.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-haiku-4-5": (0.80, 4.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gemini-3-flash-preview": (0.75, 3.75),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash": (0.10, 0.40),
}


@dataclass
class SampleCalibrationSummary:
    total_cases: int
    exact_allocation_matches: int
    exact_unallocated_matches: int
    disagreements: list[dict[str, str]]


def _load_csv_rows(path: Path) -> tuple[Optional[list[str]], list[dict[str, str]]]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def _alloc_map(raw_json: str) -> dict[tuple[str, str], float]:
    items = json.loads(raw_json)
    out: dict[tuple[str, str], float] = {}
    for a in items:
        key = ((a.get("scope") or {}).get("scope_id", ""), a.get("ad_variant_id", ""))
        out[key] = round(float(a.get("allocation_usd", 0.0)), 2)
    return out


def calibrate_against_sample(
    output_rows: list[dict[str, str]],
    sample_output_csv: Path,
) -> SampleCalibrationSummary:
    """Compare output rows against `dataset/sample_output.csv` as calibration reference (Section 8.4 & 12)."""
    _, ref_rows = _load_csv_rows(sample_output_csv)
    pred_by_id = {r["case_id"]: r for r in output_rows}
    exact_alloc = 0
    exact_unalloc = 0
    disagreements: list[dict[str, str]] = []

    for ref in ref_rows:
        cid = ref["case_id"]
        pred = pred_by_id.get(cid)
        if pred is None:
            disagreements.append(
                {
                    "case_id": cid,
                    "classification": "bug",
                    "detail": "Missing from predicted output CSV.",
                }
            )
            continue
        p_alloc = _alloc_map(pred["allocations_json"])
        r_alloc = _alloc_map(ref["allocations_json"])
        p_un = round(float(pred["unallocated_budget_usd"]), 2)
        r_un = round(float(ref["unallocated_budget_usd"]), 2)
        alloc_ok = p_alloc == r_alloc
        un_ok = abs(p_un - r_un) <= 0.01
        if alloc_ok:
            exact_alloc += 1
        if un_ok:
            exact_unalloc += 1
        if not (alloc_ok and un_ok):
            disagreements.append(
                {
                    "case_id": cid,
                    "classification": "not_understood_needs_review",
                    "detail": f"pred_alloc={p_alloc} (unalloc={p_un}) vs sample_alloc={r_alloc} (unalloc={r_un})",
                }
            )

    return SampleCalibrationSummary(
        total_cases=len(ref_rows),
        exact_allocation_matches=exact_alloc,
        exact_unallocated_matches=exact_unalloc,
        disagreements=disagreements,
    )


def evaluate_batch(
    *,
    input_csv: Path,
    output_csv: Path,
    cleaned_db: Path,
    traces_dir: Path,
    llm_client: Optional[LLMClient] = None,
    sample_reference_csv: Optional[Path] = None,
    require_traces: bool = True,
    workers: int = 1,
) -> tuple[BatchIntegrityResult, list[CaseVerdict], Optional[SampleCalibrationSummary]]:
    """Run full batch integrity + per-case deterministic (and optional soft-judge) evaluation."""
    _, input_rows = _load_csv_rows(input_csv)
    out_fieldnames, output_rows = _load_csv_rows(output_csv)

    input_ids = [r["case_id"] for r in input_rows]
    input_budget_map = {r["case_id"]: parse_optional_float(r.get("budget_usd")) for r in input_rows}
    integrity = check_batch_integrity(input_ids, out_fieldnames, output_rows)

    store = DataStore(cleaned_db)
    tracer = TraceWriter(traces_dir)
    out_by_id: dict[str, list[dict[str, str]]] = {}
    for r in output_rows:
        out_by_id.setdefault((r.get("case_id") or "").strip(), []).append(r)

    def _eval_one(cid: str) -> CaseVerdict:
        rows_for_cid = out_by_id.get(cid, [])
        if not rows_for_cid:
            return CaseVerdict(
                case_id=cid,
                verdict="FAIL",
                is_fallback=False,
                failure_category="MISSING_OUTPUT_ROW",
                narrative_source="missing",
                trace_ref="missing_trace",
                findings=[
                    CheckFinding(
                        "row_integrity",
                        "MISSING_OUTPUT_ROW",
                        "FAIL",
                        f"Input case_id '{cid}' is missing from output CSV.",
                    )
                ],
            )

        row = rows_for_cid[0]
        trace = tracer.read_trace(cid)
        v = evaluate_case_deterministic(
            case_id=cid,
            row=row,
            store=store,
            trace=trace,
            raw_input_budget=input_budget_map.get(cid),
        )
        if len(rows_for_cid) > 1:
            v.findings.append(
                CheckFinding(
                    "row_integrity",
                    "DUPLICATE_CASE_ID",
                    "FAIL",
                    f"case_id '{cid}' appears {len(rows_for_cid)} times in output CSV.",
                )
            )
            v.verdict = "FAIL"
            v.failure_category = v.failure_category or "DUPLICATE_CASE_ID"

        if require_traces and trace is None and not v.is_fallback:
            v.findings.append(
                CheckFinding(
                    "evidence",
                    "MISSING_TRACE",
                    "WARN",
                    f"Trace file traces/{cid}.json not found.",
                )
            )
            if v.verdict == "PASS":
                v.verdict = "WARN"

        # Optional soft LLM judge (only on non-fallback rows when LLM is enabled)
        if llm_client is not None and llm_client.enabled and not v.is_fallback:
            bundle = store.get_case_bundle(cid)
            judge_out, judge_calls = run_soft_judge(bundle, row, llm_client)
            for jc in judge_calls:
                tracer.record_usage(jc)
            if judge_out is not None:
                v.judge_result = judge_out.model_dump(mode="json")
                for item in judge_out.items:
                    if item.verdict in ("unsupported", "over-attributed"):
                        sev = "FAIL" if item.verdict == "over-attributed" or judge_out.overall == "FAIL" else "WARN"
                        v.findings.append(
                            CheckFinding(
                                "reasoning",
                                f"JUDGE_CHECK_{item.check}_{item.verdict.upper().replace('-', '_')}",
                                sev,
                                f"Soft judge check {item.check}: {item.reason}",
                            )
                        )
                if any(f.severity == "FAIL" for f in v.findings):
                    v.verdict = "FAIL"
                    v.failure_category = v.failure_category or "JUDGE_FAIL"
                elif any(f.severity == "WARN" for f in v.findings) and v.verdict == "PASS":
                    v.verdict = "WARN"

        return v

    if workers > 1 and len(input_ids) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            verdicts = list(pool.map(_eval_one, input_ids))
    else:
        verdicts = [_eval_one(cid) for cid in input_ids]

    calibration = (
        calibrate_against_sample(output_rows, sample_reference_csv)
        if sample_reference_csv is not None and sample_reference_csv.is_file()
        else None
    )
    return integrity, verdicts, calibration


def render_evaluation_md(
    *,
    input_csv: Path,
    output_csv: Path,
    integrity: BatchIntegrityResult,
    verdicts: list[CaseVerdict],
    judge_mode: str,
    calibration: Optional[SampleCalibrationSummary] = None,
) -> str:
    """Render Section 12 `evaluation.md` with summary statistics at the top and one verdict per case_id."""
    total = len(verdicts)
    pass_cnt = sum(1 for v in verdicts if v.verdict == "PASS")
    warn_cnt = sum(1 for v in verdicts if v.verdict == "WARN")
    fail_cnt = sum(1 for v in verdicts if v.verdict == "FAIL")
    fallback_cnt = sum(1 for v in verdicts if v.is_fallback)
    templated_cnt = sum(1 for v in verdicts if v.narrative_source == "templated")
    llm_cnt = sum(1 for v in verdicts if v.narrative_source == "llm")

    fail_cats = Counter(v.failure_category for v in verdicts if v.verdict == "FAIL" and v.failure_category)
    warn_codes = Counter(f.code for v in verdicts for f in v.findings if f.severity == "WARN")

    lines: list[str] = [
        "# Evaluation Report",
        "",
        f"- **Generated:** {datetime.now().isoformat(timespec='seconds')}",
        f"- **Input requests:** `{input_csv.name}` ({integrity.input_count} rows)",
        f"- **Evaluated output:** `{output_csv.name}` ({integrity.output_count} rows)",
        f"- **Evaluator mode:** `{judge_mode}`",
        f"- **Batch row integrity:** `{'PASS' if integrity.passed else 'FAIL'}` "
        f"(header_valid={integrity.header_valid}, missing={len(integrity.missing_case_ids)}, "
        f"duplicates={len(integrity.duplicate_case_ids)}, extra={len(integrity.extra_case_ids)})",
        "",
        "## Summary Statistics",
        "",
        "| Metric | Count | Share |",
        "|---|---:|---:|",
        f"| Total evaluated cases | {total} | 100.0% |",
        f"| **PASS** | {pass_cnt} | {(100.0 * pass_cnt / total) if total else 0.0:.1f}% |",
        f"| **WARN** | {warn_cnt} | {(100.0 * warn_cnt / total) if total else 0.0:.1f}% |",
        f"| **FAIL** | {fail_cnt} | {(100.0 * fail_cnt / total) if total else 0.0:.1f}% |",
        f"| Fallback rows (counted as FAIL per Section 9.5) | {fallback_cnt} | {(100.0 * fallback_cnt / total) if total else 0.0:.1f}% |",
        f"| Templated narrative cases | {templated_cnt} | {(100.0 * templated_cnt / total) if total else 0.0:.1f}% |",
        f"| LLM narrative cases | {llm_cnt} | {(100.0 * llm_cnt / total) if total else 0.0:.1f}% |",
        "",
    ]

    if integrity.errors:
        lines.extend(["### Batch Integrity Errors", ""])
        for err in integrity.errors:
            lines.append(f"- {err}")
        lines.append("")

    if fail_cats:
        lines.extend(["### Failure Categories", "", "| Failure Category | Count |", "|---|---:|"])
        for cat, cnt in fail_cats.most_common():
            lines.append(f"| `{cat}` | {cnt} |")
        lines.append("")
    else:
        lines.extend(["### Failure Categories", "", "- None (`0` FAIL cases).", ""])

    if warn_codes:
        lines.extend(["### Warning Breakdown", "", "| Warning Code | Count |", "|---|---:|"])
        for code, cnt in warn_codes.most_common():
            lines.append(f"| `{code}` | {cnt} |")
        lines.append("")

    if calibration is not None:
        lines.extend(
            [
                "## Sample Calibration Reference (`dataset/sample_output.csv`)",
                "",
                "Sample outputs are used strictly as a calibration reference, not ground truth.",
                "",
                f"- **Exact allocation match:** {calibration.exact_allocation_matches}/{calibration.total_cases}",
                f"- **Exact unallocated budget match:** {calibration.exact_unallocated_matches}/{calibration.total_cases}",
                f"- **Disagreements:** {len(calibration.disagreements)}",
                "",
            ]
        )
        if calibration.disagreements:
            lines.extend(["| case_id | Classification | Detail |", "|---|---|---|"])
            for d in calibration.disagreements:
                lines.append(f"| `{d['case_id']}` | `{d['classification']}` | {d['detail']} |")
            lines.append("")

    lines.extend(
        [
            "## Per-Case Verdicts",
            "",
            "| case_id | Verdict | Narrative | Fallback | Trace | Reasons |",
            "|---|---|---|---|---|---|",
        ]
    )
    for v in verdicts:
        reason = v.summary_reason().replace("|", "\\|").replace("\n", " ")
        fb_str = f"yes (`{v.failure_category}`)" if v.is_fallback else "no"
        lines.append(
            f"| `{v.case_id}` | **{v.verdict}** | `{v.narrative_source}` | {fb_str} | `{v.trace_ref}` | {reason} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_usage_report_md(
    *,
    usage_log_path: Path,
    total_requests: int,
    run_mode_note: str,
    pricing_per_1m: Optional[dict[str, tuple[float, float]]] = None,
) -> str:
    """Generate Section 13 `usage_report.md` strictly from recorded `usage_log.jsonl` (never fabricated)."""
    pricing = pricing_per_1m or DEFAULT_PRICING_PER_1M
    records: list[LLMCallRecord] = []
    if usage_log_path.is_file():
        for line in usage_log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                records.append(LLMCallRecord.model_validate_json(line))

    by_model: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in records:
        key = (rec.provider, rec.model)
        bucket = by_model.setdefault(
            key,
            {
                "calls": 0,
                "live_calls": 0,
                "cached_calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "purposes": Counter(),
            },
        )
        bucket["calls"] += 1
        if rec.cached:
            bucket["cached_calls"] += 1
        else:
            bucket["live_calls"] += 1
            bucket["input_tokens"] += rec.input_tokens
            bucket["output_tokens"] += rec.output_tokens
        bucket["purposes"][rec.purpose] += 1

    total_calls = sum(b["calls"] for b in by_model.values())
    total_live = sum(b["live_calls"] for b in by_model.values())
    total_cached = sum(b["cached_calls"] for b in by_model.values())
    total_in = sum(b["input_tokens"] for b in by_model.values())
    total_out = sum(b["output_tokens"] for b in by_model.values())
    total_tok = total_in + total_out

    total_cost = 0.0
    model_rows: list[str] = []
    for (provider, model), b in sorted(by_model.items()):
        in_rate, out_rate = pricing.get(model, (0.0, 0.0))
        cost = (b["input_tokens"] / 1_000_000.0) * in_rate + (b["output_tokens"] / 1_000_000.0) * out_rate
        total_cost += cost
        purp_str = ", ".join(f"{k}:{v}" for k, v in sorted(b["purposes"].items()))
        rate_note = f"${in_rate:.2f}/${out_rate:.2f}" if model in pricing else "unlisted (0.00)"
        model_rows.append(
            f"| `{provider}` | `{model}` | {b['calls']} ({b['live_calls']} live / {b['cached_calls']} cache) | "
            f"{b['input_tokens']:,} | {b['output_tokens']:,} | {b['input_tokens'] + b['output_tokens']:,} | "
            f"{rate_note} | ${cost:.6f} | {purp_str} |"
        )

    avg_tok = (total_tok / total_requests) if total_requests > 0 else 0.0
    cost_per_req = (total_cost / total_requests) if total_requests > 0 else 0.0

    lines: list[str] = [
        "# Token & Cost Usage Report",
        "",
        f"- **Generated:** {datetime.now().isoformat(timespec='seconds')}",
        f"- **Run scope:** {total_requests} scored requests",
        f"- **Execution mode:** {run_mode_note}",
        f"- **Source log:** `{usage_log_path.name}` ({len(records)} recorded model call events)",
        "",
        "## Overall Totals",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Total requests evaluated | {total_requests} |",
        f"| Total model calls (live / cached) | {total_calls} ({total_live} live / {total_cached} cached) |",
        f"| Total input tokens (billable live calls) | {total_in:,} |",
        f"| Total output tokens (billable live calls) | {total_out:,} |",
        f"| Total tokens | {total_tok:,} |",
        f"| Average tokens per request | {avg_tok:,.2f} |",
        f"| Estimated total cost (USD) | ${total_cost:.6f} |",
        f"| Estimated cost per request (USD) | ${cost_per_req:.6f} |",
        "",
        "## Per-Model Breakdown",
        "",
    ]

    if model_rows:
        lines.extend(
            [
                "| Provider | Model | Calls | Input Tokens | Output Tokens | Total Tokens | Pricing (In/Out per 1M) | Est. Cost (USD) | Purposes |",
                "|---|---|---:|---:|---:|---:|---|---:|---|",
            ]
            + model_rows
            + [""]
        )
    else:
        lines.extend(
            [
                "No LLM API calls were executed during this run (deterministic `--no-llm` baseline mode: 0 calls, 0 input tokens, 0 output tokens, $0.00 cost).",
                "",
            ]
        )

    lines.extend(
        [
            "## Pricing Assumptions",
            "",
            "When live LLM calls are enabled, estimated costs are computed strictly from billable (non-cached) input and output token counts recorded in `traces/usage_log.jsonl` using per-1M-token reference rates:",
            "",
            "| Model | Input USD / 1M | Output USD / 1M |",
            "|---|---:|---:|",
        ]
    )
    for model_name, (in_r, out_r) in sorted(pricing.items()):
        lines.append(f"| `{model_name}` | ${in_r:.2f} | ${out_r:.2f} |")
    lines.append("")
    return "\n".join(lines)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Evaluate marketing budget agent outputs and generate reports.")
    p.add_argument("--input", type=Path, default=None, help="Input requests CSV (defaults to dataset/marketing_requests.csv or sample).")
    p.add_argument("--output", type=Path, default=None, help="Agent output CSV to evaluate.")
    p.add_argument("--traces-dir", type=Path, default=None, help="Directory containing per-case trace JSON files.")
    p.add_argument("--cleaned-db", type=Path, default=CODE_DIR / "cleaned" / "cleaned.sqlite", help="Path to cleaned.sqlite.")
    p.add_argument("--report-out", type=Path, default=None, help="Destination path for evaluation.md.")
    p.add_argument("--usage-out", type=Path, default=None, help="Optional destination path for usage_report.md.")
    p.add_argument("--sample", action="store_true", help="Evaluate sample run and calibrate against dataset/sample_output.csv.")
    p.add_argument("--no-llm", action="store_true", help="Run deterministic checks only (skip optional Appendix C LLM judge).")
    p.add_argument("--workers", type=int, default=1, help="Concurrent worker threads for batch evaluation.")
    return p.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    dataset_dir = REPO_ROOT / "dataset"

    if args.sample:
        input_csv = args.input or (dataset_dir / "sample_marketing_requests.csv")
        output_csv = args.output or (CODE_DIR / "cleaned" / "sample_pred_output.csv")
        traces_dir = args.traces_dir or (CODE_DIR / "cleaned" / "sample_traces")
        report_out = args.report_out or (CODE_DIR / "cleaned" / "sample_evaluation.md")
        sample_ref = dataset_dir / "sample_output.csv"
    else:
        input_csv = args.input or (dataset_dir / "marketing_requests.csv")
        output_csv = args.output or (REPO_ROOT / "output.csv")
        traces_dir = args.traces_dir or (CODE_DIR / "traces")
        report_out = args.report_out or (CODE_DIR / "evaluation" / "evaluation.md")
        sample_ref = None

    llm_client = LLMClient(enabled=not args.no_llm, cache_dir=CODE_DIR / ".cache")
    judge_mode = (
        f"deterministic + soft_judge ({llm_client.provider}/{llm_client.judge_model})"
        if llm_client.enabled
        else "deterministic_only (--no-llm)"
    )

    integrity, verdicts, calibration = evaluate_batch(
        input_csv=input_csv,
        output_csv=output_csv,
        cleaned_db=args.cleaned_db,
        traces_dir=traces_dir,
        llm_client=llm_client,
        sample_reference_csv=sample_ref,
        require_traces=True,
        workers=max(1, args.workers),
    )

    report_md = render_evaluation_md(
        input_csv=input_csv,
        output_csv=output_csv,
        integrity=integrity,
        verdicts=verdicts,
        judge_mode=judge_mode,
        calibration=calibration,
    )
    report_out.parent.mkdir(parents=True, exist_ok=True)
    report_out.write_text(report_md, encoding="utf-8", newline="\n")

    if args.usage_out is not None:
        usage_md = render_usage_report_md(
            usage_log_path=traces_dir / "usage_log.jsonl",
            total_requests=integrity.input_count,
            run_mode_note=judge_mode,
        )
        args.usage_out.parent.mkdir(parents=True, exist_ok=True)
        args.usage_out.write_text(usage_md, encoding="utf-8", newline="\n")

    pass_cnt = sum(1 for v in verdicts if v.verdict == "PASS")
    warn_cnt = sum(1 for v in verdicts if v.verdict == "WARN")
    fail_cnt = sum(1 for v in verdicts if v.verdict == "FAIL")
    print(
        f"Evaluated {len(verdicts)} case(s) -> PASS={pass_cnt}, WARN={warn_cnt}, FAIL={fail_cnt} "
        f"| integrity={'PASS' if integrity.passed else 'FAIL'} | report={report_out}"
    )
    return 0 if (integrity.passed and fail_cnt == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())

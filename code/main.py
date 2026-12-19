"""CLI entry point for "Are the Campaigns Working?" marketing budget agent.

Usage examples:
  python code/main.py --no-llm                  # Full 500-case deterministic baseline -> output.csv
  python code/main.py --sample --no-llm         # 37 sample cases -> code/cleaned/sample_pred_output.csv
  python code/main.py --case-id case_142 --no-llm
  python code/main.py --limit 10 --resume --no-llm
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

# Ensure `code/` is importable whether invoked as `python code/main.py` or `python -m main`
CODE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.cleaning import parse_optional_float, run_cleaning_pipeline
from agent.data import DataAccessError, DataStore
from agent.llm import LLMClient
from agent.planner import plan_case
from agent.schemas import OUTPUT_COLUMNS, make_fallback_row
from agent.trace import CaseTrace, TraceWriter


def _load_input_rows(csv_path: Path) -> list[dict[str, str]]:
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _load_existing_output(out_path: Path) -> dict[str, dict[str, str]]:
    if not out_path.is_file():
        return {}
    existing: dict[str, dict[str, str]] = {}
    with open(out_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != list(OUTPUT_COLUMNS):
            return {}
        for row in reader:
            cid = row.get("case_id", "")
            if cid:
                existing[cid] = row
    return existing


def _write_output_csv(out_path: Path, rows: list[dict[str, object]]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(f, fieldnames=list(OUTPUT_COLUMNS), lineterminator="\n")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)


def run_batch(
    *,
    dataset_dir: Path,
    cleaned_dir: Path,
    traces_dir: Path,
    cache_dir: Path,
    output_path: Path,
    sample: bool = False,
    case_id: Optional[str] = None,
    limit: Optional[int] = None,
    resume: bool = False,
    no_llm: bool = False,
    rebuild_clean: bool = False,
    llm_client: Optional[LLMClient] = None,
    workers: int = 1,
) -> dict[str, int]:
    """Run the agent across selected input rows and write schema-valid output CSV (1 row per input case_id)."""
    cleaned_db = cleaned_dir / "cleaned.sqlite"
    if rebuild_clean or not cleaned_db.is_file():
        run_cleaning_pipeline(
            dataset_dir=dataset_dir,
            cleaned_dir=cleaned_dir,
            report_path=CODE_DIR / "docs" / "data_quality_report.md",
        )

    input_csv = dataset_dir / ("sample_marketing_requests.csv" if sample else "marketing_requests.csv")
    input_rows = _load_input_rows(input_csv)

    if case_id is not None:
        input_rows = [r for r in input_rows if r["case_id"] == case_id]
        if not input_rows:
            raise SystemExit(f"case_id '{case_id}' not found in {input_csv}")
    elif limit is not None:
        input_rows = input_rows[:limit]

    existing_rows = _load_existing_output(output_path) if resume else {}
    tracer = TraceWriter(traces_dir)
    if not resume and case_id is None and limit is None and not sample:
        tracer.reset_usage_log()

    llm = llm_client if llm_client is not None else LLMClient(enabled=(not no_llm), cache_dir=cache_dir)

    store: Optional[DataStore] = None
    db_init_err: Optional[str] = None
    try:
        store = DataStore(cleaned_db)
    except DataAccessError as exc:
        db_init_err = str(exc)

    def _process_one(raw_req: dict[str, str]) -> tuple[dict[str, object], str]:
        cid = raw_req["case_id"]
        if resume and cid in existing_rows and tracer.trace_path(cid).is_file():
            return existing_rows[cid], "resumed"

        # Parse budget safely from raw CSV row in case DB fails or budget is unparseable (Section 9.2)
        parsed_budget: Optional[float] = None
        budget_unparseable = False
        try:
            parsed_budget = parse_optional_float(raw_req.get("budget_usd"))
            if parsed_budget is None or parsed_budget < 0:
                budget_unparseable = True
                parsed_budget = None
        except (ValueError, TypeError):
            budget_unparseable = True
            parsed_budget = None

        if budget_unparseable:
            fb_row = make_fallback_row(
                case_id=cid,
                known_budget_usd=None,
                failure_category="unparseable_budget",
                detail=f"Input budget_usd='{raw_req.get('budget_usd')}' could not be parsed as a non-negative number.",
                needed_for_plan="Supply a valid numeric budget_usd in marketing_requests.csv.",
            )
            tr = CaseTrace(
                case_id=cid,
                timestamp=TraceWriter.now_iso(),
                narrative_source="fallback",
                self_check_passed=False,
                self_check_errors=["unparseable_budget"],
                is_fallback=True,
                failure_category="unparseable_budget",
                final_output_row=fb_row.to_csv_dict(),
            )
            tracer.write_trace(tr)
            return fb_row.to_csv_dict(), "fallback"

        if store is None:
            fb_row = make_fallback_row(
                case_id=cid,
                known_budget_usd=parsed_budget,
                failure_category="database_access_failure",
                detail=db_init_err or "Cleaned database unavailable.",
                needed_for_plan="Rebuild code/cleaned/cleaned.sqlite from dataset/.",
            )
            tr = CaseTrace(
                case_id=cid,
                timestamp=TraceWriter.now_iso(),
                budget_usd=parsed_budget,
                unallocated_budget_usd=parsed_budget,
                narrative_source="fallback",
                self_check_passed=False,
                self_check_errors=["database_access_failure"],
                is_fallback=True,
                failure_category="database_access_failure",
                final_output_row=fb_row.to_csv_dict(),
            )
            tracer.write_trace(tr)
            return fb_row.to_csv_dict(), "fallback"

        row, tr = plan_case(
            case_id=cid,
            store=store,
            llm=llm,
            tracer=tracer,
            dataset_dir=dataset_dir,
            known_budget_override=parsed_budget,
        )
        if tr.is_fallback:
            return row.to_csv_dict(), "fallback"
        return row.to_csv_dict(), ("llm" if tr.narrative_source == "llm" else "templated")

    output_records: list[dict[str, object]] = []
    counts = {"total": len(input_rows), "processed": 0, "resumed": 0, "fallbacks": 0, "llm_narratives": 0, "templated_narratives": 0}

    if workers > 1 and len(input_rows) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_process_one, input_rows))
    else:
        results = [_process_one(r) for r in input_rows]

    for rec, kind in results:
        output_records.append(rec)
        if kind == "resumed":
            counts["resumed"] += 1
        else:
            counts["processed"] += 1
            if kind == "fallback":
                counts["fallbacks"] += 1
            elif kind == "llm":
                counts["llm_narratives"] += 1
            else:
                counts["templated_narratives"] += 1

    # Always preserve exact input case_id coverage (1 row per selected input row, no duplicates)
    assert len(output_records) == len(input_rows), "Output row count mismatch!"
    _write_output_csv(output_path, output_records)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the marketing budget allocation agent.")
    parser.add_argument("--case-id", type=str, default=None, help="Run a single case_id.")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N requests.")
    parser.add_argument("--sample", action="store_true", help="Run against dataset/sample_marketing_requests.csv.")
    parser.add_argument("--resume", action="store_true", help="Reuse completed cases from existing output/traces.")
    parser.add_argument("--no-llm", action="store_true", help="Disable all LLM calls (deterministic baseline).")
    parser.add_argument("--rebuild-clean", action="store_true", help="Rebuild cleaned.sqlite before running.")
    parser.add_argument("--output", type=Path, default=None, help="Output CSV path.")
    parser.add_argument("--traces-dir", type=Path, default=CODE_DIR / "traces", help="Per-case traces directory.")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent worker threads (preserves input row order).")
    args = parser.parse_args()

    default_out = (
        (CODE_DIR / "cleaned" / "sample_pred_output.csv")
        if args.sample
        else (REPO_ROOT / "output.csv")
    )
    out_path = args.output or default_out

    counts = run_batch(
        dataset_dir=REPO_ROOT / "dataset",
        cleaned_dir=CODE_DIR / "cleaned",
        traces_dir=args.traces_dir,
        cache_dir=CODE_DIR / ".cache" / "llm",
        output_path=out_path,
        sample=args.sample,
        case_id=args.case_id,
        limit=args.limit,
        resume=args.resume,
        no_llm=args.no_llm,
        rebuild_clean=args.rebuild_clean,
        workers=max(1, args.workers),
    )
    print(f"Completed run -> {out_path} | stats={counts}")


if __name__ == "__main__":
    main()

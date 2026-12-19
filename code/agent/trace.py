"""Per-case trace writer and usage log recorder (Phase 4)."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field


class LLMCallRecord(BaseModel):
    timestamp: str
    case_id: str
    purpose: str  # "narrative" | "creative_inspect" | "judge"
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False
    success: bool = True
    error: Optional[str] = None


class CaseTrace(BaseModel):
    """Structured per-case audit trace persisted to `code/traces/<case_id>.json`."""

    case_id: str
    timestamp: str
    campaign_id: Optional[str] = None
    as_of: Optional[str] = None
    decision_deadline: Optional[str] = None
    budget_usd: Optional[float] = None
    objective: Optional[str] = None
    secondary_rule: Optional[str] = None
    cutoff_excluded_counts: dict[str, int] = Field(default_factory=dict)
    retrieved_ids: dict[str, list[str]] = Field(default_factory=dict)
    creative_clearance_audits: list[dict[str, Any]] = Field(default_factory=list)
    visual_inspection_tasks: list[dict[str, Any]] = Field(default_factory=list)
    candidate_evaluations: list[dict[str, Any]] = Field(default_factory=list)
    allocation_mode: Optional[str] = None
    allocations: list[dict[str, Any]] = Field(default_factory=list)
    unallocated_budget_usd: Optional[float] = None
    unallocated_reasons: list[str] = Field(default_factory=list)
    completed_ab_analyses: list[dict[str, Any]] = Field(default_factory=list)
    peer_comparability: list[dict[str, Any]] = Field(default_factory=list)
    test_feasibility_slots: list[dict[str, Any]] = Field(default_factory=list)
    narrative_source: str = "templated"  # "llm" | "templated" | "fallback"
    llm_calls: list[LLMCallRecord] = Field(default_factory=list)
    self_check_passed: bool = True
    self_check_errors: list[str] = Field(default_factory=list)
    repair_attempts: int = 0
    is_fallback: bool = False
    failure_category: Optional[str] = None
    error_traceback: Optional[str] = None
    final_output_row: dict[str, Any] = Field(default_factory=dict)


class TraceWriter:
    """Persists one JSON trace file per case and an append-only JSONL LLM usage log."""

    def __init__(self, traces_dir: Path):
        self.traces_dir = Path(traces_dir)
        self.traces_dir.mkdir(parents=True, exist_ok=True)
        self.usage_log_path = self.traces_dir / "usage_log.jsonl"
        self._lock = threading.Lock()

    def trace_path(self, case_id: str) -> Path:
        return self.traces_dir / f"{case_id}.json"

    def write_trace(self, trace: CaseTrace) -> Path:
        path = self.trace_path(trace.case_id)
        payload = json.dumps(trace.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
        with self._lock:
            path.write_text(payload, encoding="utf-8", newline="\n")
        return path

    def read_trace(self, case_id: str) -> Optional[CaseTrace]:
        path = self.trace_path(case_id)
        if not path.is_file():
            return None
        return CaseTrace.model_validate_json(path.read_text(encoding="utf-8"))

    def record_usage(self, call: LLMCallRecord) -> None:
        line = json.dumps(call.model_dump(mode="json"), ensure_ascii=False) + "\n"
        with self._lock:
            with open(self.usage_log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(line)

    def reset_usage_log(self) -> None:
        if self.usage_log_path.exists():
            self.usage_log_path.unlink()

    @staticmethod
    def now_iso() -> str:
        return datetime.now().isoformat(timespec="seconds")

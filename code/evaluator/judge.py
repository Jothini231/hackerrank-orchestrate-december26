"""Optional soft LLM judge using Appendix C (`prompts/judge.md`).

Uses a separate prompt and judge model where configured. When LLM is disabled (`--no-llm`),
returns None cleanly without fabricating scores.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel

from agent.llm import LLMClient, load_system_prompt
from agent.schemas import CaseBundle
from agent.trace import LLMCallRecord

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


class JudgeItem(BaseModel):
    check: int
    verdict: Literal["supported", "unsupported", "over-attributed"]
    reason: str


class JudgeLLMOutput(BaseModel):
    items: list[JudgeItem]
    overall: Literal["PASS", "WARN", "FAIL"]


def run_soft_judge(
    bundle: CaseBundle,
    row: dict[str, str],
    llm: Optional[LLMClient],
) -> tuple[Optional[JudgeLLMOutput], list[LLMCallRecord]]:
    """Run Appendix C 6-check LLM audit on one campaign plan (no-op if LLM disabled)."""
    if llm is None or not llm.enabled:
        return None, []

    sys_prompt = load_system_prompt(PROMPTS_DIR / "judge.md")
    payload = {
        "case_id": bundle.request.case_id,
        "question": bundle.request.question,
        "as_of": bundle.request.as_of,
        "budget_usd": bundle.request.budget_usd,
        "objective": bundle.request.objective,
        "secondary_limit": f"{bundle.request.secondary_metric} {bundle.request.secondary_operator} {bundle.request.secondary_limit_pct}%",
        "ab_isolation": [
            {"comparison_id": a.comparison_id, "is_isolating": a.is_isolating, "reason": a.isolation_reason}
            for a in bundle.ab_tests
        ],
        "plan": {
            "allocations": json.loads(row["allocations_json"]),
            "unallocated_budget_usd": row["unallocated_budget_usd"],
            "decision_metrics": json.loads(row["decision_metrics_json"]),
            "creative_recommendations": json.loads(row["creative_recommendations_json"]),
            "comparisons": json.loads(row["comparisons_json"]),
            "evidence_refs": json.loads(row["evidence_refs_json"]),
            "rationale": row["rationale"],
        },
    }
    return llm.call_json(
        case_id=bundle.request.case_id,
        cache_scope_id=f"judge_{bundle.request.case_id}",
        purpose="judge",
        model=llm.judge_model,
        system_prompt=sys_prompt,
        user_payload=payload,
        response_model=JudgeLLMOutput,
    )

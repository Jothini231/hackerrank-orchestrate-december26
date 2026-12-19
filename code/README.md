# Are the Campaigns Working? — Marketing Budget Agent & Evaluator

Deterministic-core, LLM-assisted marketing budget allocation agent and independent evaluator for **HackerRank Orchestrate · December 2026 ("Are the Campaigns Working?")**.

## 1. Architecture Overview

All business logic, SQLite cutoff filtering, metric recomputation from raw counts, secondary-limit compliance, caps/headroom enforcement, budget reconciliation, and JSON schema validation execute in **plain, independently testable Python**. LLMs are strictly confined to multimodal creative clearance inspection (images and `.mp4` videos), narrative wording written from already-computed facts, and the optional soft evaluator audit. Even with `--no-llm` or API unavailability, every request produces a valid, conservative, schema-compliant plan.

```text
code/
├── main.py                      # Agent CLI (--case-id, --limit, --sample, --resume, --no-llm, --workers)
├── requirements.txt             # Minimal Python 3.10 dependencies
├── .env.example                 # Environment variable template (zero secrets committed)
├── agent/
│   ├── cleaning.py              # Reproducible raw-to-clean pipeline -> code/cleaned/cleaned.sqlite
│   ├── data.py                  # Read-only cutoff-enforcing (<= as_of) DataStore
│   ├── metrics.py               # Exact rational metric recomputation & 4-state status taxonomy
│   ├── eligibility.py           # Scope eligibility, active limits, shared caps, compliance gating
│   ├── allocator.py             # Principled ranking, clamping, block & full-budget allocation
│   ├── creative.py              # Deterministic + multimodal creative clearance & video timestamp anchoring
│   ├── experiments.py           # Completed A/B isolation/pooling, peer comparability, proposed test feasibility
│   ├── schemas.py               # Pydantic contracts for cleaned records, OutputRow, and Section 9 fallbacks
│   ├── llm.py                   # Temperature-0 JSON-validated LLM client (.env auto-load, cache, 429 backoff)
│   ├── trace.py                 # Thread-safe per-case JSON trace writer & JSONL usage logger
│   └── planner.py               # End-to-end orchestrator, post-LLM verification, self-check/repair, fallback barrier
├── evaluator/
│   ├── checks.py                # Independent deterministic Evidence, Reasoning, Decision, Row Integrity & Fallback checks
│   ├── judge.py                 # Optional Appendix C 6-check soft LLM judge (separate judge model)
│   ├── seeded_failures.py       # 7 seeded bad-plan mutators + valid fallback control
│   └── run_eval.py              # Batch evaluator CLI -> evaluation.md + usage_report.md
├── evaluation/
│   ├── main.py                  # Thin CLI wrapper forwarding to evaluator.run_eval
│   ├── evaluation.md            # Full 500-case evaluation report (summary stats + 1 verdict per case_id)
│   └── usage_report.md          # Token & cost usage report strictly from final 500-case run
├── prompts/
│   ├── creative_inspect.md      # Versioned Appendix A multimodal inspection prompt
│   ├── narrative.md             # Versioned Appendix B rationale & test-design prompt
│   └── judge.md                 # Versioned Appendix C independent soft judge prompt
├── docs/
│   ├── data_map.md              # Complete database & join map
│   ├── data_dictionary.md       # Column-level schema & metric definitions
│   ├── data_quality_report.md   # Cleaning audit log & intentional dataset traps
│   └── allocation_method.md     # Principled allocation rules & 37-sample calibration log
├── traces/                      # One JSON audit trace per scored case + usage_log.jsonl
└── tests/                       # 55 pytest unit, integration, and seeded-failure tests
```

---

## 2. Setup Instructions

Requires **Python 3.10+** (verified on Python 3.10.11, Windows PowerShell).

```powershell
# 1. Create and activate a local virtual environment (excluded from submission ZIPs)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r code\requirements.txt

# 3. (Optional) Configure an LLM provider in repo-root `.env` or `code\.env`
# Copy `code\.env.example` to `.env` and set GEMINI_API_KEY (or ANTHROPIC_API_KEY / OPENAI_API_KEY).
# Never commit `.env` or embed secrets in code.
```

---

## 3. Exact Commands to Reproduce

Run all commands from the repository root (`hackerrank-orchestrate-december26/`).

### A. Reproduce `output.csv` (all 500 scored requests) + per-case traces
```powershell
# With LLM provider configured in .env (multimodal visual clearance + LLM narratives):
.\.venv\Scripts\python.exe code\main.py --workers 2

# Deterministic baseline (zero LLM calls, 100% reproducible):
.\.venv\Scripts\python.exe code\main.py --no-llm
```
- Automatically builds `code/cleaned/cleaned.sqlite` from read-only `dataset/` if missing (add `--rebuild-clean` to force rebuild).
- Writes `output.csv` at the repository root (500 rows, UTF-8, LF, exact 8-column schema) and 500 traces in `code/traces/case_*.json`.
- Supports `--case-id case_500`, `--limit 10`, `--sample`, and `--resume`.

### B. Reproduce `code/evaluation/evaluation.md` and `code/evaluation/usage_report.md`
```powershell
# Deterministic + independent soft LLM judge (uses separate judge model):
.\.venv\Scripts\python.exe code\evaluator\run_eval.py --workers 2 --report-out code\evaluation\evaluation.md --usage-out code\evaluation\usage_report.md

# Deterministic checks only (--no-llm):
.\.venv\Scripts\python.exe code\evaluator\run_eval.py --no-llm --report-out code\evaluation\evaluation.md --usage-out code\evaluation\usage_report.md
```
*(You can also invoke `code\evaluation\main.py` with the same flags.)*

### C. Run the full test suite (55 pytest tests including 7 seeded-failure proofs)
```powershell
$env:PYTHONPATH="code"; .\.venv\Scripts\python.exe -m pytest code\tests\ -v
```

---

## 4. How Comparisons & Experiments Are Used

1. **Completed A/B Tests (`agent/experiments.py`):**
   - Every completed comparison in `ab_tests.sqlite` published `<= as_of` is audited for **element isolation** (single creative element varied with audience, placement, channel, offer, and language held fixed) and **multi-delivery arm poolability** (deliveries within an arm are summed from raw counts only when experimentally comparable; non-poolable multi-delivery arms are flagged and never blindly combined).
   - Element-level causal credit is permitted **only** when `is_isolating=True`; otherwise comparisons are strictly reported as **whole-ad only**.
   - Language comparisons explicitly inspect both `ad_copy_language` (detected from ad copy) and `audience_language_norm` (scope targeting setting).
2. **Peer Benchmarks:**
   - Peer ads (`ad_source='peer'`) are used as performance benchmarks **only** when goal/objective, audience, channel/language, and measurement window are comparable; non-comparable peers (and funnel-only past campaign extracts lacking qualifying outcomes/secondary metrics) are flagged as creative ideas only.
3. **Proposed A/B Tests:**
   - Whenever more evidence or an unallocated test budget can change the decision, the planner designs a comparison naming both arms, what changes, what stays fixed, and a primary + secondary decision rule.
   - When the request or signed `ad_limits` note specifies test prices or a use-by deadline, the agent computes exact total cost (`2 × per_arm + one_time_setup`) compared against `unallocated_budget_usd` (which strictly excludes test costs), checks per-arm audience capacity, and computes exact settlement date (`start_date + ceil(required / daily_cap) + review_days`).

---

## 5. How the Evaluator Works

The evaluator (`code/evaluator/`) is independent of the planner and audits every row of `output.csv` against `cleaned.sqlite` and `code/traces/`:

- **Batch Row Integrity (`check_batch_integrity`):** Verifies the exact 8-column header order, 1-to-1 `case_id` match against `dataset/marketing_requests.csv`, zero duplicates, zero omissions, and valid single-line JSON arrays in every `_json` cell.
- **Evidence (Deterministic):** Independently queries `cleaned.sqlite` for post-`as_of` record IDs (`FUTURE_DATA_LEAK`) and quarantined IDs (`QUARANTINED_RECORD_USED`), verifies `campaign_id` matches the brief (`WRONG_BRIEF`), confirms every cited `source_id` exists in the case's in-cutoff bundle (`FABRICATED_CITATION`), and blocks citing non-comparable peers as performance benchmarks.
- **Reasoning (Deterministic + Optional Soft Judge):** Recomputes every reported primary and secondary metric from raw counts (`METRIC_VALUE_MISMATCH`, `METRIC_STATUS_MISMATCH`, `METRIC_COMPLIANCE_MISMATCH`), flags any open/pending/unavailable metric claimed as confirmed or compliant (`PROVISIONAL_USED_AS_COMPLIANCE`), catches isolated causal claims on non-isolating A/B tests (`OVER_ATTRIBUTION`), and verifies proposed test fields (arms, varied, held_fixed, decision_rule, cost, and deadline checks).
- **Decision & Fallbacks (Deterministic):** Verifies scope/ad eligibility (`WRONG_OR_INELIGIBLE_SCOPE`, `INELIGIBLE_AD`), secondary compliance on every funded placement, ad limits, scope caps, shared caps (`CAP_BREACH`), indivisible-block / full-budget-alternative constraints, and exact budget reconciliation (`allocations + unallocated == budget`). Any Section 9 fallback row is always marked `FAIL` (`FALLBACK_CASE_FAILED` if valid, `MALFORMED_FALLBACK_ROW` if allocations/metrics are populated or budget is guessed).
- **Seeded-Failure Proofs (`evaluator/seeded_failures.py`):** Pytest verifies the evaluator catches all 7 required bad plans (`future_data_use`, `cap_breach`, `wrong_scope`, `fabricated_citation`, `over_attribution`, `provisional_as_compliance`, `malformed_fallback_row`) while distinguishing a properly formed fallback row.
- **Sample Calibration (`dataset/sample_output.csv`):** Used strictly as a calibration reference (25 dev / 12 unseen holdout). Achieved **37/37** exact allocation and unallocated-budget match with zero threshold tuning.

---

## 6. Final 500-Case Run Summary, Costs & Sources of Nondeterminism

- **Output Coverage:** 500/500 scored `case_id`s in `output.csv`, 500/500 traces in `code/traces/`, **0 fallbacks**, **0 deterministic `FAIL`s**, batch row integrity **`PASS`**.
- **Deterministic vs Soft-Judge Verdicts (`code/evaluation/evaluation.md`):**
  - **Deterministic evaluator alone:** `PASS=486`, `WARN=14` (remaining visual-clearance cases deferred after `gemini-3.5-flash-lite` reached its daily RPD limit), `FAIL=0`.
  - **Full evaluator (`deterministic + gemini-3.1-flash-lite` soft judge):** `PASS=338`, `WARN=139`, `FAIL=23` (`JUDGE_FAIL`). Manual audit of the 23 soft-judge `FAIL`s confirmed 0 deterministic constraint breaches; most reflect the lightweight judge model confusing historical delivery `spend_usd` in `decision_metrics_json` with new rollout `allocation_usd` or quoting the user prompt's over-attribution claim rather than the agent's rebuttal. All verdicts are preserved verbatim without editing.
- **LLM Usage & Cost (`code/evaluation/usage_report.md`):**
  - Models used: `gemini-3-flash-preview` (multimodal creative inspection), `gemini-3.5-flash-lite` (multimodal creative inspection + narratives), and `gemini-3.1-flash-lite` (independent soft judge).
  - Totals: **1,335 calls** (1,318 live / 17 cached), **1,470,732 input tokens**, **269,133 output tokens** (**1,739,865 total**, `3,479.73` avg/request), estimated total cost **$0.9691** (**$0.001938/request**).
- **Sources of Nondeterminism:**
  1. **Deterministic core (`--no-llm`):** Fully deterministic (identical SQLite sorting, exact `fractions.Fraction` math, explicit tie-breakers, fixed templates).
  2. **LLM calls (enabled mode):** Even at `temperature=0`, remote provider serving can exhibit minor token-level variation across uncached runs, and provider rate limits (RPM/RPD HTTP 429) can cause individual cases to degrade gracefully to templated wording or `visual_pending_no_llm` if quotas are exhausted. On-disk caching in `code/.cache/llm/` makes repeated runs with the same prompts reproducible.

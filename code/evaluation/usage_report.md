# Token & Cost Usage Report

- **Generated:** 2026-12-13T09:38:01
- **Run scope:** 500 scored requests
- **Execution mode:** deterministic + soft_judge (gemini/gemini-3.1-flash-lite)
- **Source log:** `usage_log.jsonl` (1335 recorded model call events)

## Overall Totals

| Metric | Value |
|---|---:|
| Total requests evaluated | 500 |
| Total model calls (live / cached) | 1335 (1318 live / 17 cached) |
| Total input tokens (billable live calls) | 1,470,732 |
| Total output tokens (billable live calls) | 269,133 |
| Total tokens | 1,739,865 |
| Average tokens per request | 3,479.73 |
| Estimated total cost (USD) | $0.969100 |
| Estimated cost per request (USD) | $0.001938 |

## Per-Model Breakdown

| Provider | Model | Calls | Input Tokens | Output Tokens | Total Tokens | Pricing (In/Out per 1M) | Est. Cost (USD) | Purposes |
|---|---|---:|---:|---:|---:|---|---:|---|
| `gemini` | `gemini-3-flash-preview` | 74 (72 live / 2 cache) | 17,801 | 3,258 | 21,059 | $0.75/$3.75 | $0.025568 | creative_inspect:74 |
| `gemini` | `gemini-3.1-flash-lite` | 500 (500 live / 0 cache) | 839,357 | 115,067 | 954,424 | $0.25/$1.50 | $0.382440 | judge:500 |
| `gemini` | `gemini-3.5-flash-lite` | 761 (746 live / 15 cache) | 613,574 | 150,808 | 764,382 | $0.30/$2.50 | $0.561092 | creative_inspect:69, narrative:692 |

## Pricing Assumptions

When live LLM calls are enabled, estimated costs are computed strictly from billable (non-cached) input and output token counts recorded in `traces/usage_log.jsonl` using per-1M-token reference rates:

| Model | Input USD / 1M | Output USD / 1M |
|---|---:|---:|
| `claude-3-5-haiku-latest` | $0.80 | $4.00 |
| `claude-3-5-sonnet-latest` | $3.00 | $15.00 |
| `claude-haiku-4-5` | $0.80 | $4.00 |
| `claude-haiku-5-5` | $0.80 | $4.00 |
| `claude-sonnet-4-5` | $3.00 | $15.00 |
| `claude-sonnet-5-5` | $3.00 | $15.00 |
| `gemini-2.0-flash` | $0.10 | $0.40 |
| `gemini-2.5-flash` | $0.30 | $2.50 |
| `gemini-2.5-flash-lite` | $0.10 | $0.40 |
| `gemini-2.5-pro` | $1.25 | $10.00 |
| `gemini-3-flash-preview` | $0.75 | $3.75 |
| `gemini-3.1-flash-lite` | $0.25 | $1.50 |
| `gemini-3.5-flash-lite` | $0.30 | $2.50 |
| `gpt-4o` | $2.50 | $10.00 |
| `gpt-4o-mini` | $0.15 | $0.60 |

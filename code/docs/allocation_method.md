# Allocation Method & Calibration Report (Phase 2)

This document defines the deterministic eligibility, ranking, and budget allocation methodology implemented in `code/agent/eligibility.py` and `code/agent/allocator.py`, derived strictly from:
1. Challenge requirements (`problem_statement.md`, `dataset/output_json.md`, Hard Rules 4.1–4.17).
2. Observed data properties across all 500 scored requests (`code/docs/data_map.md`, `code/docs/data_quality_report.md`).
3. Explicit business constraints in campaign briefs, `marketing_requests.question`, `case_scopes`, and `ad_limits`.

Sample outputs (`dataset/sample_output.csv`) were used **only** as post-hoc calibration references in Section 4 (25 dev / 12 holdout split per Section 8.4).

---

## 1. Pipeline Overview (Section 8.2)

For each request (`CaseBundle` loaded with `<= as_of` cutoff enforced in `data.py`):

1. **Candidate Construction (`eligibility.py`)**:
   - Group in-cutoff deliveries by `(scope_id, ad_id)`.
   - For the 10 scored cases with 2 deliveries on the same `(scope_id, ad_id)` (multi-delivery A/B treatment arms), inspect `ab_tests_clean.poolability`:
     - If `poolable` (9 cases: verified disjoint roster/randomization in same eligible scope), pool raw spend, impressions, clicks, outcomes, and secondary numerator/denominator via `pool_arm_metrics()`.
     - If `non_poolable` (e.g., `case_58` open reconciliation), do **not** blindly pool; exclude from funding.
2. **Hard Eligibility & Secondary Compliance Gate (`eligibility.py`)**:
   Exclude any `(scope_id, ad_id)` failing ANY requirement:
   - Non-campaign ad (`ad_source != 'campaign'`).
   - Scope ineligible (`eligible != True`) or zero scope cap (`max_spend_usd == 0.0`).
   - Active `ad_limit` (`reported_on <= as_of AND effective_on <= as_of`) sets `max_spend_usd == 0.0` or `remaining_capacity == 0`.
   - Optional Phase 3 creative clearance gate fails (`creative_eligibility[(scope_id, ad_id)] == False`).
   - Primary metric not `measured` (`missing`, `undefined`, or `provisional`/`pending`).
   - Secondary limit compliance not established (`establishes_compliance != True` — excludes breach, `missing`, `undefined`, and `provisional`/`pending`/`partial_window`, per Hard Rule 4.7; the only non-settled pass is an explicitly requested fixed-cohort worst-case mathematical bound such as `case_642` where even the worst-case rate satisfies `<= 2%`).
   - Non-positive `net_value` (`<= 0`) when `objective == 'net_value'`.
3. **Effective Placement Headroom (`eligibility.py`)**:
   - `scope_cap = budget_usd` if `scope.max_spend_usd IS NULL` else `min(budget_usd, scope.max_spend_usd)`.
   - Clamp by active `ad_limit.max_spend_usd` when present.
   - If active `ad_limit.remaining_capacity > 0` and historical CPO is valid (`outcomes > 0`, `spend_usd > 0`), clamp by `remaining_capacity * (spend_usd / outcomes)`.
4. **Mode Selection & Ranking (`allocator.py`)**:
   - **`indivisible_block`** (10 scored cases): request specifies *"Book at most one complete block at its signed amount. No partial blocks."* Filter to affordable compliant blocks (`block_price <= budget_usd` and `<= scope_cap`), rank by `projected_outcomes = floor(block_price * outcomes / spend_usd)` DESC, book at most one complete block, leave remainder unallocated.
   - **`full_budget_alternative`** (10 scored cases): request specifies *"full-budget alternatives. Use at most one and leave the budget unallocated if neither offers positive net value."* Filter to affordable compliant alternatives with `projected_net_value_usd > 0`, rank by `projected_net_value_usd` DESC, book at most one, else allocate `$0`.
   - **`standard`** (480 scored cases): global greedy fractional-knapsack allocation ranked by exact marginal-dollar efficiency (`Fraction`), clamping every placement by remaining budget, remaining scope cap, effective ad headroom, and remaining active shared ad caps (`active_shared_caps`).
5. **Reconciliation & Invariant Verification**:
   - Recompute `remaining_budget`, `remaining_scope_cap`, and `remaining_shared_cap` after every allocation.
   - Assert exact reconciliation (`sum(allocations) + unallocated == budget_usd`), zero cap/limit/shared-cap breaches, and 100% eligibility/compliance on funded placements.

---

## 2. Principled Justification of Design Choices & 500-Case Impact (Section 8.3)

Baseline summary across all **500 scored requests** (Phase 2 standalone, prior to Phase 3 multimodal creative clearance overrides):
- Total budget across 500 cases: **\$70,136.00**
- Allocated: **\$63,430.00** | Unallocated: **\$6,706.00** (`143/500` cases have `unallocated_budget_usd > 0`)
- Modes: `standard` = **480**, `indivisible_block` = **10**, `full_budget_alternative` = **10**
- Cases with `0` allocations (`100%` unallocated): **2** (`case_429` — 0 compliant ads; `case_470` — both full-budget alternatives yield negative net value `-\$35.25` and `-\$44.00`)

| Design Choice | Requirement / Data Motivation | Alternatives Considered & Rejected | Effect on 500 Scored Requests |
|---|---|---|---|
| **Global greedy fractional-knapsack (`one_winner_per_scope=False`)** | Maximize client objective per marginal dollar subject to scope caps, ad limits, shared caps, and budget. When a scope's top ad hits an ad-specific stock cap below the scope cap, remaining eligible scope headroom can legitimately fund a compliant runner-up. | (a) *Proportional/softmax weighting across ads*: dilutes budget into inferior ads when superior ads have remaining headroom, violating objective optimization. (b) *Hard 1-ad-per-scope cap (`one_winner_per_scope=True`)*: leaves supported spend unallocated when an ad hits a stock cap below the scope cap (caught on dev calibration `case_26`). | Changes **2/500** scored cases (`case_103`, `case_188`) prior to Phase 3 creative clearance; both are creative-clearance cases where Phase 3 disqualifies the non-cleared ad anyway. |
| **Marginal-dollar efficiency ranking (`outcomes/spend` for CPO & MCO; `net_value/spend` for standard `net_value`)** | Exact fractional-knapsack optimality: allocating each marginal dollar to the placement with highest expected return per dollar maximizes total outcomes / net value and minimizes blended CPO. Computed via exact `fractions.Fraction`. | Ranking by raw historical `net_value` or raw historical `outcomes` ignores differences in historical spend across deliveries/scopes (biased toward whichever ad happened to run a larger historical test). | Differs from raw historical count/value order on **0/500** standard `net_value` cases and **0/500** standard `max_confirmed_outcomes` cases (because historical spend is matched or winners dominate on both), while guaranteeing mathematical optimality whenever historical spend differs (e.g., `case_12` sample). |
| **Minimum evidence threshold: `outcomes > 0` & settled secondary (`denominator > 0`)** | No arbitrary sample-size cutoff exists in the briefs or `problem_statement.md`; all mature deliveries in the dataset carry substantial cohorts (`denominator >= 9`). Requiring `outcomes > 0` for CPO prevents division by zero (`undefined`), and requiring settled secondary compliance enforces Hard Rule 4.7. | Imposing an arbitrary threshold like `outcomes >= 20` or `denominator >= 50` would wrongly drop genuine compliant placements on small-budget tests (e.g., `case_01` has `12` orders and `25` installs). | Excludes **10** zero-outcome placements (`undefined` CPO) and **128** placements with `missing` or `provisional` secondary metrics across the 537-case archive. |
| **Minimum allocation size: `\$1.00`** | Avoids meaningless sub-dollar dust allocations (`\$0.01`) while permitting any integer-dollar remainder. | `\$0.01` (allows dust spend) or higher arbitrary minimums like `\$10`/`\$25` (unjustified by briefs; would drop valid small caps). | Changes **0/500** scored cases vs. `\$0.01` (all budgets and caps in the dataset are whole dollars). |
| **Deterministic tie-breaking: Secondary safety margin DESC -> Historical qualifying outcomes DESC -> `(scope_id, ad_id)`** | When two compliant placements have identical primary efficiency, preferring the placement with greater safety margin inside the client's secondary limit reduces compliance breach risk; preferring higher outcome volume favors lower estimation variance. | Random tie-breaking (breaks reproducibility) or pure alphabetical order (ignores secondary risk). | **29/500** scored cases have top-2 compliant ads in the same scope tied on primary value — virtually all are creative-clearance placement-review cases resolved cleanly once Phase 3 supplies `creative_eligibility`. |
| **Provisional / open-window treatment: Strict exclusion (no provisional funding)** | Phase 0 audit verified **0** sources (briefs, `problem_statement.md`, 537 requests) permit provisional funding. Only a `measured` secondary metric within limit (or an explicitly requested fixed-cohort worst-case mathematical proof, as in `case_642`) establishes compliance. | Allowing partial-window or pending funding (violates Hard Rule 4.7 and `problem_statement.md`). | Excludes all `76` pending secondary placements from funding across the archive; enables mathematical worst-case pass on `case_642` (`0%`–`2% <= 2%`) and blocks `case_643` (`1%`–`3% > 2%`). |
| **Active shared ad caps (`effective_on <= as_of`)** | 18 scored requests explicitly specify temporal shared caps covering two ads together (e.g., `case_82`: `\$110` for `ad_135 + ad_136`). | Ignoring shared caps violates explicit request limits. | Changes allocations on **9/500** scored cases where combined individual caps exceed the active shared cap. |

---

## 3. Interaction with Phase 3 (Creative Clearance Hook)

41 scored cases include creative/artwork/CTA/video-window clearance rules in `ad_limits.reason` (e.g., `case_103` requires CTA `"Request a demo"`, `case_188` requires a single image rather than an 8-image carousel, `case_126` requires specific played video footage, `case_638`/`case_639` check storefront address cropping).

To keep business math completely decoupled from creative inspection (Rule 3.5), `evaluate_candidates()` and `allocate_budget()` accept an optional `creative_eligibility: dict[tuple[str, str], tuple[bool, str]]` map. Phase 3 populates this map deterministically/multimodally and re-invokes `allocate_budget()`, ensuring creative-clearance disqualifications automatically clamp/redirect budget without changing any allocator code.

---

## 4. Sample Calibration Report (Section 8.4 — 25 Dev / 12 Holdout)

The 37 worked samples in `dataset/sample_output.csv` were split deterministically (`random.Random(202612).shuffle`) into:
- **Dev split (25 cases):** `case_01`–`case_10`, `case_17`, `case_18`, `case_21`–`case_28`, `case_30`, `case_31`, `case_33`, `case_636`, `case_637`
- **Holdout split (12 cases, kept unseen until after dev fix):** `case_11`–`case_16`, `case_19`, `case_20`, `case_29`, `case_32`, `case_34`, `case_35`

### Initial Dev Run (Before Fix)
- Exact allocation + unallocated match: **24 / 25**
- Single disagreement: **`case_26`**
  - Ours (with initial `one_winner_per_scope=True`): `scope_113/ad_120=\$87`, `scope_70/ad_120=\$25`, `unallocated=\$50`.
  - Sample reference: `scope_113/ad_120=\$87`, `scope_70/ad_120=\$25`, `scope_70/ad_117=\$50`, `unallocated=\$0`.
  - **Classification: (a) Bug in implementation.** In `case_26`, `ad_120` in Florida (`scope_70`, scope cap `\$105`) hit an inventory stock limit (`\$25`), leaving `\$80` of eligible scope headroom and a second compliant ad (`ad_117`, CPO `\$7.11`). Blocking `ad_117` via an artificial `one_winner_per_scope=True` cap had no basis in `problem_statement.md` or `case_scopes.sqlite`.
  - **Fix applied:** Changed default to `one_winner_per_scope=False` (pure global greedy fractional-knapsack subject to scope caps, ad limits, capacity limits, shared caps, and remaining budget).

### Final Calibration Results (After Fix — Zero Threshold Tuning)

| Split | Cases | Exact Allocation + Unallocated Match | Decision Metrics Exact Match (Primary + Secondary + Status + `meets_limit`) | Remaining Disagreements |
|---|---:|---:|---:|---:|
| **Dev split (2/3)** | 25 | **25 / 25** | **189 / 189** | 0 |
| **Holdout split (1/3, unseen overfitting check)** | 12 | **12 / 12** | **81 / 81** | 0 |
| **Total** | **37** | **37 / 37** | **270 / 270** | **0** |

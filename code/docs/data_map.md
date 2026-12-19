# Data Map — "Are the Campaigns Working?" (HackerRank Orchestrate, Dec 2026)

This document maps all files, SQLite databases, tables, keys, cross-database joins, date semantics, metric definitions, provisional-funding findings, and open ambiguities observed directly in `dataset/` (read-only inspection).

---

## 1. Repository & Dataset Inventory

| Path | Type | Count / Size | Purpose |
|---|---|---|---|
| `dataset/marketing_requests.csv` | CSV | 500 rows, 13 columns | Scored client budget requests (`case_36` through `case_643`, non-contiguous IDs) |
| `dataset/sample_marketing_requests.csv` | CSV | 37 rows, 13 columns | Sample requests (`case_01`–`case_35`, `case_636`, `case_637`; 0 overlap with scored) |
| `dataset/sample_output.csv` | CSV | 37 rows, 8 columns | Worked reference plans matching `sample_marketing_requests.csv` by `case_id` |
| `dataset/output.csv` | CSV | 0 data rows, 8 columns | Blank submission header template |
| `dataset/output_json.md` | Markdown | 108 lines | JSON cell schema guide and examples |
| `dataset/campaign_briefs/*.md` | Markdown | 30 files | Shared briefs (`campaign_01`–`campaign_30`), one per client campaign |
| `dataset/media/` | Media dir | 88 files across 39 brand subdirs (60 `.jpg`, 28 `.mp4`) | Creative assets referenced by `ads.media_path` (all 88 referenced after splitting multiline carousel paths; 0 missing, 0 orphaned) |
| `dataset/ads.sqlite` | SQLite | 1 table (`ads`), 221 rows | Client (`ad_source='campaign'`, 207) and peer (`ad_source='peer'`, 14) ad creatives |
| `dataset/case_scopes.sqlite` | SQLite | 1 table (`case_scopes`), 1,239 rows | Client scopes (1,194 across all 537 cases) and peer scopes (45 with `case_id IS NULL`) |
| `dataset/delivery_report.sqlite` | SQLite | 1 table (`delivery_report`), 2,155 rows | Ad delivery performance (impressions, clicks, interactions, video starts, spend) |
| `dataset/outcome_reports.sqlite` | SQLite | 1 table (`outcome_reports`), 4,571 rows | Funnel (`2,289`) and qualifying outcome (`2,282`) count snapshots with `reported_on` and `settles_on` |
| `dataset/secondary_reports.sqlite` | SQLite | 1 table (`secondary_reports`), 2,193 rows | Secondary metric numerator/denominator snapshots with `window_days`, `reported_on`, and `settles_on` |
| `dataset/ad_limits.sqlite` | SQLite | 1 table (`ad_limits`), 792 rows | Temporal ad-by-scope spend/capacity limits, indivisible block quotes, finance terms, test quotes, and creative clearance notes |
| `dataset/ab_tests.sqlite` | SQLite | 1 table (`ab_tests`), 210 rows (98 comparisons) | Completed A/B test arm assignments, randomization/audit notes, varied/fixed attributes |
| `dataset/video_segment_metrics.sqlite` | SQLite | 1 table (`video_segment_metrics`), 594 rows (270 deliveries) | Millisecond timestamp playback retention and CTA clicks anchored to the original linked video |

---

## 2. Core Identifiers & What Each Identifies

| Identifier | Table(s) Where Primary / Defining | Exact Entity Identified | Cardinality / Scope |
|---|---|---|---|
| `campaign_id` | `dataset/campaign_briefs/*.md` (`campaign_01`–`campaign_30`); `ads.campaign_id`; `marketing_requests.campaign_id` | One of the 30 client marketing campaigns (shared brand, goal, target market concept, qualifying outcome concept, total campaign budget). | 30 distinct values. Multiple requests (`case_id`) and multiple ads (`ad_id`, both `campaign` and `peer` ads relevant to that campaign) share a `campaign_id`. |
| `case_id` | `marketing_requests.csv` (500) + `sample_marketing_requests.csv` (37) = 537 total; `case_scopes.case_id` | A single point-in-time client budget decision request with its own `as_of` cutoff, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct`, and `question`. | 537 distinct values across scored + sample (0 overlap). 100% of 537 `case_id`s appear in `case_scopes` (and no extra non-null `case_id`s exist in `case_scopes`). |
| `scope_id` | `case_scopes.scope_id` (PK); FK in `delivery_report.scope_id` and `ad_limits.scope_id` | A specific delivery slice (country, region, audience, platform, channel, device, OS, language, age_band) belonging either to one `case_id` (client scope, with `eligible` in `{0,1}` and optional `max_spend_usd`) or to no case (`case_id IS NULL`, `eligible IS NULL`, `max_spend_usd IS NULL`, used exclusively by `peer` ad deliveries). | 1,239 distinct values (1,194 client scopes, 45 peer scopes). `allocations_json` and `decision_metrics_json` reference placements by `(ad_variant_id, scope_id)`. |
| `ad_id` | `ads.ad_id` (PK); FK in `delivery_report.ad_id` and `ad_limits.ad_id` | One ad creative variant (`ad_copy`, `cta`, `media_path`, `brand`, `ad_source` in `{'campaign','peer'}`) associated with a `campaign_id`. Called `ad_variant_id` in `output.csv`. | 221 distinct values (207 `campaign`, 14 `peer`). Note: two distinct `ad_id`s can point to the same master video file while playing different millisecond windows (tracked via `video_segment_metrics` per `delivery_id`). |
| `delivery_id` | `delivery_report.delivery_id` (PK); FK in `outcome_reports`, `secondary_reports`, `ab_tests`, `video_segment_metrics` | One historical flight/delivery record of one `ad_id` in one `scope_id` on one `delivery_date`, with its observed impressions, clicks, interactions, video starts, and `spend_usd`. | 2,155 distinct values (2,110 client, 45 peer). Every `delivery_id` links to 1 `scope_id` and 1 `ad_id`. Multiple deliveries can exist for the same `(scope_id, ad_id)` (10 pairs, all in multi-delivery A/B treatment arms). |

---

## 3. Cross-Database Entity Relationship Diagram & Join Paths

No SQLite-enforced `FOREIGN KEY` constraints exist across the separate `.sqlite` files; all cross-database joins are logical joins verified at 100% referential integrity (0 orphan keys across all 8 databases):

```mermaid
erDiagram
    CAMPAIGN_BRIEFS ||--o{ MARKETING_REQUESTS : "campaign_id"
    CAMPAIGN_BRIEFS ||--o{ ADS : "campaign_id"
    MARKETING_REQUESTS ||--o{ CASE_SCOPES : "case_id"
    CASE_SCOPES ||--o{ DELIVERY_REPORT : "scope_id"
    ADS ||--o{ DELIVERY_REPORT : "ad_id"
    CASE_SCOPES ||--o{ AD_LIMITS : "scope_id"
    ADS ||--o{ AD_LIMITS : "ad_id"
    DELIVERY_REPORT ||--o{ OUTCOME_REPORTS : "delivery_id"
    DELIVERY_REPORT ||--o{ SECONDARY_REPORTS : "delivery_id"
    DELIVERY_REPORT ||--o{ AB_TESTS : "delivery_id"
    DELIVERY_REPORT ||--o{ VIDEO_SEGMENT_METRICS : "delivery_id"
```

### Verified Join Rules
1. **Request -> Brief**: `marketing_requests.campaign_id` -> `dataset/campaign_briefs/*.md` (parsed from `- **Campaign ID** \`campaign_XX\``; 30/30 exact 1:1 match).
2. **Request -> Client Scopes**: `marketing_requests.case_id = case_scopes.case_id` (all 537 cases matched; 3 client scopes have `eligible=0` and 0 deliveries).
3. **Request -> Peer Ads & Peer Deliveries**: `marketing_requests.campaign_id = ads.campaign_id AND ads.ad_source = 'peer'` -> `delivery_report.ad_id = ads.ad_id` -> `case_scopes.scope_id = delivery_report.scope_id` (where `case_scopes.case_id IS NULL`). All 45 deliveries in `case_id IS NULL` scopes are `peer` ads, and all 2,110 deliveries in non-null `case_id` scopes are `campaign` ads (0 cross-campaign leakage).
4. **Scope -> Deliveries**: `case_scopes.scope_id = delivery_report.scope_id`.
5. **Delivery -> Ad Creative**: `delivery_report.ad_id = ads.ad_id`.
6. **Delivery -> Outcomes**: `delivery_report.delivery_id = outcome_reports.delivery_id` (filter `reported_on <= as_of`, take latest snapshot per `(delivery_id, event)`).
7. **Delivery -> Secondary Metrics**: `delivery_report.delivery_id = secondary_reports.delivery_id` (filter `metric = request.secondary_metric` and `reported_on <= as_of`, take latest snapshot per `(delivery_id, metric)`).
8. **Scope + Ad -> Ad Limits**: `(case_scopes.scope_id, delivery_report.ad_id) = (ad_limits.scope_id, ad_limits.ad_id)` (filter `reported_on <= as_of` and `effective_on <= as_of` for active limits; note future releases where `reported_on <= as_of < effective_on` separately).
9. **Delivery -> A/B Tests**: `delivery_report.delivery_id = ab_tests.delivery_id` (filter `reported_on <= as_of`; group by `comparison_id`, then `arm_id`; note 14 of 98 comparisons have 3 rows because `arm_02` spans 2 deliveries).
10. **Delivery -> Video Segments**: `delivery_report.delivery_id = video_segment_metrics.delivery_id` (filter `reported_on <= as_of`; order by `segment_start_ms`).

---

## 4. Campaign Briefs Mapping (30 Campaigns)

All 30 briefs follow an identical 3-section structure (`## What the campaign is about`, `## Success criteria`, `## Budget`) with 6 metadata bullets (`Campaign ID`, `Primary metric`, `Qualifying outcome`, `Total budget`, `Testing allowance`, `Decision deadline`):

| `campaign_id` | Brief File | Campaign Title |
|---|---|---|
| `campaign_01` | `ikea.md` | IKEA · Get the free wall-anchoring kit |
| `campaign_02` | `target.md` | Target · Sell more Apple gifts |
| `campaign_03` | `starbucks.md` | Starbucks · From ad click to first app order |
| `campaign_04` | `cadbury.md` | Cadbury · Secret Santa Postal Service |
| `campaign_05` | `postman.md` | Postman · Get more platform engineering guide downloads |
| `campaign_06` | `att.md` | AT&T · Switch the whole household |
| `campaign_07` | `dailyobjects.md` | DailyObjects · Sell the Stack Leatherette case |
| `campaign_08` | `apple.md` | Apple · Get more shoppers to price a phone trade-in |
| `campaign_09` | `samsung.md` | Samsung · Make the Galaxy switch feel easier |
| `campaign_10` | `nvidia.md` | NVIDIA · Get infrastructure teams to download the AI factory guide |
| `campaign_11` | `barnes-and-noble.md` | Barnes & Noble · Sell Calico Critters playsets through Barnes & Noble |
| `campaign_12` | `ramp.md` | Ramp · Get finance teams to attend a Ramp AI-spend demo |
| `campaign_13` | `fanout.md` | Fanout · Publish the first cross-post |
| `campaign_14` | `draftkings.md` | DraftKings · Get football fans through their first app session |
| `campaign_15` | `red-bull.md` | Red Bull · Get Red Bull into the festive shop |
| `campaign_16` | `amul.md` | Amul · Bring people to a new Amul parlour |
| `campaign_17` | `renault.md` | Renault · Get small fleets to a Kangoo test drive |
| `campaign_18` | `amazon.md` | Amazon · Win the first Amazon Grocery basket |
| `campaign_19` | `flipkart.md` | Flipkart · Turn a Flipkart app visit into a first order |
| `campaign_20` | `nike.md` | Nike · Sell the Air Monarch IV on and off the field |
| `campaign_21` | `puma.md` | PUMA · Turn early-access interest into a first PUMA app order |
| `campaign_22` | `chagee.md` | CHAGEE · Sell the new tiramisu teas |
| `campaign_23` | `stripe.md` | Stripe · Get merchants to complete their first Payment Link checkout |
| `campaign_24` | `lovable.md` | Lovable · Get first-time builders to publish a working project |
| `campaign_25` | `jbl.md` | JBL · Sell Soundgear Clips for everyday plans |
| `campaign_26` | `bose.md` | Bose · Sell the Bose Coastal Collection before it sells out |
| `campaign_27` | `hersheys.md` | Hershey’s · Sell the new HERSHEY’S Creme Bars |
| `campaign_28` | `linkedin.md` | LinkedIn · Get B2B marketers to launch their first LinkedIn ad |
| `campaign_29` | `cursor.md` | Cursor · Get developers to review their first Cursor agent change |
| `campaign_30` | `github.md` | GitHub · Get more teams to complete a first GitHub Copilot app workflow |

---

## 5. Date Fields & Cutoff Semantics

All date columns across all CSVs and SQLite tables are ISO-8601 `YYYY-MM-DD` strings (0 malformed dates observed).

| Field | Table(s) | Range Observed | Meaning & Cutoff Rule |
|---|---|---|---|
| `as_of` | `marketing_requests.csv`, `sample_marketing_requests.csv` | `2026-01-13` .. `2026-12-20` | **Hard evidence cutoff.** No report, limit, comparison, or segment metric with `reported_on > as_of` (or delivery with `delivery_date > as_of`) may be used for today's decision. |
| `decision_deadline` | `marketing_requests.csv`, `sample_marketing_requests.csv` | `2026-01-17` .. `2026-12-23` | Always `>= as_of` (0 inversions). Deadline by which the budget decision must be finalized; used when evaluating whether a pending report (`settles_on`) or proposed test can settle in time. |
| `delivery_date` | `delivery_report` | `2025-02-18` .. `2026-12-09` | Date the historical ad delivery ran. 0 rows have `delivery_date > as_of`. |
| `reported_on` | `outcome_reports`, `secondary_reports`, `ad_limits`, `ab_tests`, `video_segment_metrics` | `2025-02-19` .. `2026-12-25` | Publication/reporting date of that snapshot or record. **Post-`as_of` traps exist:** 54 rows in `outcome_reports`, 71 rows in `secondary_reports`, and 116 rows in `ad_limits` have `reported_on > as_of` (0 in `ab_tests`, 0 in `video_segment_metrics`). Must filter `reported_on <= as_of` in the data layer. |
| `settles_on` | `outcome_reports`, `secondary_reports` | `2026-01-12` .. `2026-12-23` | Populated **if and only if** the snapshot is pending (`count IS NULL` in `outcome_reports` [62 rows]; `numerator IS NULL` in `secondary_reports` [77 rows]; DB `CHECK` enforces `settles_on >= reported_on`). Indicates when the settled result is expected. |
| `effective_on` | `ad_limits` | `2026-01-08` .. `2026-12-21` | Date when the ad limit / clearance / finance term takes effect. Always `>= reported_on` (`eff == rep`: 724 rows; `eff > rep`: 68 rows). All 68 `eff > rep` rows have `reported_on <= as_of` AND `effective_on > decision_deadline` (future "Next release..." clearances not yet active for today's booking). Another 116 rows have `reported_on > as_of` (post-cutoff future revisions). |

### Snapshot Superseding Rule (Critical Discovery)
- **Never sum cumulative snapshots.** Both `outcome_reports` (167 `(delivery_id, event)` pairs with >1 snapshot) and `secondary_reports` (76 `(delivery_id, metric)` pairs with >1 snapshot) publish revisions over time.
- **Outcome snapshots**: 62 pairs transition `pending (count=NULL, settles_on=...) -> settled (count=N, settles_on=NULL)`, and 105 pairs transition `numeric -> revised numeric` (e.g., `delivery_825` `228 -> 108` with `measurement_definition="Signed review replacing the cumulative snapshot..."`). Always select the single row with `MAX(reported_on)` among rows where `reported_on <= as_of`.
- **Secondary snapshots**: Most transition `pending -> settled`, **EXCEPT** cases like `case_189` (`delivery_947`, `as_of=2026-11-13`), where an earlier numeric snapshot (`2026-11-09`: `85/98`) is **superseded by a later pending reconciliation snapshot** (`2026-11-12`: `NULL/98`, `settles_on=2026-11-18`)! Therefore, always take `MAX(reported_on)` among `reported_on <= as_of` **without** filtering out `numerator IS NULL` — if the latest in-cutoff snapshot is pending, the metric's status at cutoff is pending/provisional, NOT confirmed/measured.
- **Ad limits snapshots**: 194 `(scope_id, ad_id)` pairs have >1 row (earlier provisional/draft -> signed active clearance -> future next-release revision). Filter `reported_on <= as_of AND effective_on <= as_of`, then select `MAX(effective_on), MAX(reported_on)` (tie-break by latest `limit_id` if needed; verify uniqueness in Phase 0.5).

---

## 6. Metric Definitions, Objectives & Maturity Rules

### Funnel & Delivery Metrics (recomputed from raw counts)
- `impressions`, `clicks`, `interactions`, `video_starts`, `spend_usd` come from `delivery_report`.
- `CTR = clicks / impressions` (undefined if `impressions == 0`; 0 rows have `impressions == 0` in current data, still guarded in code).
- Funnel counts live in `outcome_reports` with `stage='funnel'` (2,289 rows across many campaign-specific funnel events; 134 deliveries have >1 distinct funnel event, e.g., `dashboard_display_count`, `outbound_click`, `landing_page_session`, `engagement_interaction`). Note: 27 funnel rows have `count > clicks` — all 27 are `landing_page_session` (19) or `engagement_interaction` (8), which legitimately exceed clicks.
- Qualifying outcomes live in `outcome_reports` with `stage='outcome'` (2,282 rows; 0 deliveries have >1 distinct `stage='outcome'` event; 100% of all 537 cases have an exact match between `request.success_event` and `outcome_reports.event`).

### Primary Objectives (from `marketing_requests.objective`)
Observed distinct values across 500 scored + 37 sample requests:
1. **`cost_per_outcome`** (418 scored, 34 sample):
   - Formula: `spend_usd / qualifying_outcomes` (lower is better; `undefined`/`null` if `qualifying_outcomes == 0` or pending/missing).
   - Unit: `USD`.
2. **`net_value`** (52 scored, 2 sample):
   - Three sub-variants observed in the dataset:
     - **Standard `outcome_value_usd` provided in CSV** (36 scored, 2 sample): in `sample_output.csv` (`case_12`, `case_27`), historical `net_value = qualifying_outcomes * outcome_value_usd - spend_usd` (and `case_12` question also references net contribution per dollar of observed ad spend).
     - **Per-ad signed contribution in `ad_limits.reason` + `incentive_cost_usd` in CSV** (10 scored, e.g., `case_59`, `case_145`, `case_245`, `case_282`, `case_291`): question specifies exact full-block projection formula: `projected_outcomes = floor(reservation_price * (historical_outcomes / historical_spend))`, `net_value = projected_outcomes * (signed_contribution_usd - incentive_cost_usd) - reservation_price`, book at most one full-budget alternative and leave unallocated if `<= 0`.
     - **Per-ad signed contribution embedded in `marketing_requests.question`** (6 scored, e.g., `case_36`, `case_44`, `case_158`): both `outcome_value_usd` and `incentive_cost_usd` are blank in CSV; question states e.g. *"The signed contribution terms published and effective on 2026-12-15 are $22 per qualifying unit for ad_09 and $25 for ad_11. These amounts already reflect returns and offer credits."*
   - Unit: `USD`.
3. **`max_confirmed_outcomes`** (30 scored, 1 sample):
   - Historical count `qualifying_outcomes` (higher is better; `case_03` sample reports `unit="count"`, `value=qualifying_outcomes`).
   - Special indivisible-block sub-variant (10 scored cases, e.g., `case_54`, `case_63`, `case_197`, `case_247`, `case_307`, `case_308`, `case_440`, `case_477`, `case_520`, `case_586`): question instructs *"Book at most one complete block at its signed amount. No partial blocks. For each block, divide its quoted budget by the historical spend on that ad and multiply by the qualifying outcomes from that same delivery. Round the projected count down to a whole outcome."*
   - Unit: `count`.

### Secondary Metrics & Compliance Rules
- Stored in `secondary_reports`: `metric`, `numerator`, `denominator`, `window_days`, `reported_on`, `settles_on`.
- 100% of all 537 cases have an exact match between `request.secondary_metric` and `secondary_reports.metric` (note: 20 deliveries have 2 distinct secondary metrics — e.g. both the campaign's standard failure rate AND a special audit share metric; MUST filter by `secondary_reports.metric == request.secondary_metric`).
- Formula: `rate_pct = (numerator / denominator) * 100` (when `numerator IS NOT NULL` and `denominator > 0`).
- Operators: `<=` (490 scored, 33 sample — e.g. return/uninstall/cancellation/failure ceilings) and `>=` (10 scored, 4 sample — e.g. audit share / verification floors like `>= 82%` or `>= 94%`).
- Maturity rules:
  - DB `CHECK` guarantees: whenever `settles_on IS NOT NULL`, `numerator IS NULL` and `settles_on >= reported_on` (77 rows).
  - Across all rows where `numerator IS NOT NULL`, `(reported_on - delivery_date) >= window_days` holds for 100% of rows (0 premature non-null rows).
  - Compliance (`meets_limit`) is `true`/`false` **only** when the latest in-cutoff snapshot is settled (`numerator IS NOT NULL`, `denominator > 0`, `(reported_on - delivery_date) >= window_days`). Otherwise `meets_limit = null` and compliance is **not** established.
- **Note on Metric Status Vocabulary**: See Ambiguity #1 below regarding internal statuses (`measured`, `provisional`, `missing`, `undefined`) vs `output_json.md` statuses (`confirmed`, `pending`, `unavailable`, `partial_window`, `projected`).

---

## 7. Provisional Funding Audit (Quoted Sources)

**Finding: Neither `problem_statement.md`, nor any of the 30 `campaign_briefs/*.md`, nor any of the 500 scored requests in `marketing_requests.csv`, nor any of the 37 sample requests in `sample_marketing_requests.csv` explicitly permits provisional funding of placements whose secondary-limit compliance is unconfirmed.**

Exact supporting quotes:
1. **`problem_statement.md` (lines 7, 32)**:
   > "Leave unsupported spending unallocated and explain what would change the plan."
   > "Base today’s allocation on the evidence available by `as_of`. The proposed test is a plan for the client to consider later."
2. **`dataset/campaign_briefs/*.md` (all 30 files inspected; 0 hits for `provisional`/`interim`/`pending`/`partial`; 6 briefs explicitly require settling)**:
   - `amazon.md`: *"Decision deadline: Within four days of the reporting cutoff and after orders from the comparison window settle."*
   - `dailyobjects.md`: *"Qualifying outcome: Count each paid, fulfilled eligible Stack Leatherette order once after cancellations and returns settle."*
   - `samsung.md`: *"Qualifying outcome: Count one paid, fulfilled order for the featured Fold8 per eligible household after cancellations and returns settle."*
   - `fanout.md`, `linkedin.md`, `lovable.md`: all specify deadlines *"after ... settle."*
3. **`dataset/marketing_requests.csv` (all 500 rows scanned)**:
   - The closest mention of pending data is `case_189`, which **explicitly prohibits** funding a pending ad:
     > *"Check the practice-organization audit before booking. Use its latest published snapshot even if reconciliation is pending. ... If the latest audit is pending, defer that ad and use the settled eligible alternative if available."*
   - All 10 indivisible-block `max_confirmed_outcomes` requests (e.g., `case_54`, `case_63`, `case_197`) and all 10 full-budget `net_value` requests (e.g., `case_59`, `case_145`) explicitly state:
     > *"Use the settled historical secondary rate to check eligibility."*
4. **`dataset/sample_marketing_requests.csv` (all 37 rows scanned)**:
   - `case_01`: *"Explain why the pending Seattle text result cannot change today's booking..."*
   - `case_04`: *"Using only today's evidence, choose the pickup ad and check whether tomorrow's pending variant would beat it on cost per fulfilled order if that variant cleared the uninstall limit."*
   - `case_19`: *"Commit the dollars that can be backed now, then explain whether that pending candidate would be worth revisiting if its rate cleared."*

**Conclusion**: Provisional funding is **never permitted** in this dataset. Every funded placement must have a settled (`confirmed`/`measured`) secondary metric meeting the client's limit.

---

## 8. Ambiguities & Questions for Approval

Before proceeding to Phase 0.5 (Data Cleaning), please confirm or clarify these 6 concrete items discovered in the data:

1. **Metric status vocabulary (`output_json.md` vs Hard Rule 4.7)**:
   - `dataset/output_json.md` (and `sample_output.csv`) specifies `decision_metrics_json` `status` values: `confirmed`, `pending`, `unavailable`, `partial_window`, `projected`.
   - Hard Rule 4.7 specifies internal status semantics: `measured`, `provisional`, `missing`, `undefined`.
   - **Proposed resolution**: Enforce the 4-state internal model (`measured`, `provisional`, `missing`, `undefined`) inside the deterministic engine and traces (and evaluator checks), and serialize to the official `output_json.md` contract in `output.csv`:
     - `measured` -> `confirmed`
     - `provisional` (open window / `settles_on` future) -> `pending` (or `partial_window` if partial-window count exists)
     - `missing` / `undefined` -> `unavailable` (with `value: null`)
     - Forecasts when requested (e.g. indivisible block projections) -> `projected`
   - Please confirm this mapping is acceptable (so we satisfy both `output_json.md` scoring and Rule 4.7).

2. **`ad_limits.reason` carries critical structured business terms (beyond numeric `max_spend_usd`)**:
   - Inspection revealed that `ad_limits.reason` encodes: (a) indivisible full-block booking prices (`"No partial placement"`), (b) per-ad signed contribution USD (`"Contribution is $9.20 per qualifying order..."`), (c) test pricing, audience size, daily pacing, and review days (`case_50`), and (d) creative/CTA/crop/video-window clearance rules (`case_52`, `case_103`, `case_126`) that disqualify otherwise-eligible ads.
   - **Proposed resolution**: Parse deterministic structured fields (prices, contributions, test cost/pacing/review days, indivisible-block flag) from `ad_limits.reason` and `marketing_requests.question` in Phase 0.5/1, while preserving the raw `reason` text for creative-clearance evaluation in Phase 3. Confirm?

3. **Eligible scopes with `max_spend_usd IS NULL` (80 client scopes, 18 of which have no `ad_limits`)**:
   - In `case_scopes`, 80 `eligible=1` rows have `max_spend_usd IS NULL` (18 of them also have no `ad_limits` rows, e.g., `case_38`, `case_60`).
   - **Proposed interpretation**: `case_scopes.max_spend_usd IS NULL` on an `eligible=1` scope means *no scope-level cap below the request's `budget_usd`* (so effective scope cap = `request.budget_usd`, still bounded by any active `ad_limits.max_spend_usd`). Confirm?

4. **`ad_limits.remaining_capacity` (18 non-null rows)**:
   - 17 of the 18 rows have `remaining_capacity = 0` AND `max_spend_usd = 0.0` (both block funding).
   - The 1 remaining row is sample `case_01` (`ad-limit_01`, `scope_110`, `ad_12`: `max_spend_usd = 55.0`, `remaining_capacity = 12`). In `sample_output.csv`, `case_01` allocates `$55` (the full `max_spend_usd`, since `$55 / $9 CPO = 6.1 <= 12`).
   - **Proposed interpretation**: Treat `remaining_capacity == 0` as a hard $0 cap; if `remaining_capacity > 0`, compute `capacity_spend_cap = remaining_capacity * cpo` (when CPO is defined) and check `min(max_spend_usd, capacity_spend_cap)` — noting that **0 scored cases** currently have `remaining_capacity > 0`. Confirm?

5. **Multi-delivery A/B treatment arms (`ab_tests` with 3 rows: 14 comparisons, 10 same-scope pairs + 4 cross-scope pairs)**:
   - Example: `case_52` (`ab-test_52`) has `arm_02` split across `delivery_622` (eligible `scope_191`) and `delivery_623` (ineligible open-prospecting refill `scope_193`, with `"contains repeat shoppers... No cross-list receipt or shopper key has been signed off"`), whereas `ab-test_412` (`case_412`) has both `delivery_536` and `delivery_537` in the SAME scope `scope_135` with `"The independent post-flight roster reconciliation found one eligible assignment per subject across both arms"`.
   - **Proposed resolution**: Do NOT treat multi-delivery `(scope_id, ad_id)` rows as duplicates to drop! Keep all deliveries, and in Phase 0.5/3 classify each multi-delivery arm as **poolable** vs **non-poolable** based on scope match and `assignment_method` reconciliation status. Confirm?

6. **Environment packages**:
   - Currently Python 3.10.11 (`C:\Users\devan\AppData\Local\Programs\Python\Python310\python.exe`) has only `pip` and `setuptools` installed. Before Phase 0.5, should we create a project `.venv` (excluded from `code.zip` and Git) and install `pandas`, `pandera`, `pydantic`, `pytest`, `ftfy` (and later LLM SDKs)?

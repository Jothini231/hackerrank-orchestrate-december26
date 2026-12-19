# Data Dictionary — "Are the Campaigns Working?" (HackerRank Orchestrate, Dec 2026)

Complete schema, column types, constraints, null/zero distributions, duplicate/snapshot patterns, and verbatim example records from read-only inspection of `dataset/`.

---

## 1. CSV Files

### 1.1 `dataset/marketing_requests.csv` (500 rows) & `dataset/sample_marketing_requests.csv` (37 rows)

Both files share the exact same 13 columns. There is **0 overlap** between scored `case_id`s (`case_36`..`case_643`, 500 distinct) and sample `case_id`s (`case_01`..`case_35`, `case_636`, `case_637`, 37 distinct).

| Column | Raw Type | Empty (Scored / Sample) | Distinct (Scored / Sample) | Meaning & Observed Values |
|---|---|---|---|---|
| `case_id` | TEXT (PK) | 0 / 0 | 500 / 37 | Unique request identifier (`case_<int>`). Joins to `case_scopes.case_id`. |
| `campaign_id` | TEXT (FK) | 0 / 0 | 30 / 30 | Client campaign (`campaign_01`..`campaign_30`). Joins to `campaign_briefs/*.md` and `ads.campaign_id`. |
| `question` | TEXT | 0 / 0 | 329 / 37 | Natural-language client request. May specify qualifying outcome wording, special allocation rules (e.g., indivisible full blocks), per-ad signed contribution terms, test pricing/deadlines, creative/audit constraints, or benchmark evaluation asks. |
| `as_of` | DATE (`YYYY-MM-DD`) | 0 / 0 | 133 / 36 | Reporting cutoff date (scored: `2026-01-13`..`2026-12-20`; sample: `2026-01-17`..`2026-12-17`). Hard cutoff for all historical evidence. |
| `decision_deadline` | DATE (`YYYY-MM-DD`) | 0 / 0 | 133 / 36 | Decision finalization deadline (always `>= as_of`; scored: `2026-01-17`..`2026-12-23`). |
| `budget_usd` | REAL | 0 / 0 | 18 / 24 | Remaining client budget in USD to allocate (or leave unallocated). |
| `objective` | TEXT (Enum) | 0 / 0 | 3 / 3 | Primary optimization objective: `cost_per_outcome` (418 scored / 34 sample), `net_value` (52 / 2), `max_confirmed_outcomes` (30 / 1). |
| `success_event` | TEXT | 0 / 0 | 30 / 30 | Exact `outcome_reports.event` name for the qualifying outcome (100% exact match across all 537 cases). |
| `outcome_value_usd` | REAL (nullable) | 464 / 35 | 2 non-empty (`26.0`, `42.0`) | Value per qualifying outcome in USD for standard `net_value` requests (36 scored, 2 sample). Blank for 16 scored `net_value` requests where per-ad signed contributions live in `ad_limits.reason` (10) or `question` (6). |
| `incentive_cost_usd` | REAL (nullable) | 490 / 37 | 9 non-empty (`0.55`..`3.00`) | Per-order offer/incentive cost in USD deducted from signed contribution in 10 scored `net_value` requests. |
| `secondary_metric` | TEXT | 0 / 0 | 33 / 30 | Exact `secondary_reports.metric` name for the protected secondary guardrail (100% exact match across all 537 cases). |
| `secondary_operator` | TEXT (Enum) | 0 / 0 | 2 / 2 | Limit comparison operator: `<=` (490 scored / 33 sample) or `>=` (10 scored / 4 sample). |
| `secondary_limit_pct` | REAL | 0 / 0 | 16 / 19 | Secondary metric threshold expressed in **percent** (e.g., `10` means `10%`, compared against `100 * numerator / denominator`). |

**Example Record (`marketing_requests.csv`, row 0)**:
```json
{
  "case_id": "case_36",
  "campaign_id": "campaign_02",
  "question": "We can run one more $125 block for Target. This request is to maximize the contribution from retained eligible units while preserving our service limit. Which product should lead? Calculate value using the signed contribution per qualifying unit for each product. The signed contribution terms published and effective on 2026-12-15 are $22 per qualifying unit for ad_09 and $25 for ad_11. These amounts already reflect returns and offer credits. Count individual featured Apple units that were paid for and fulfilled, with canceled or returned units deducted.",
  "as_of": "2026-12-16",
  "decision_deadline": "2026-12-19",
  "budget_usd": "125",
  "objective": "net_value",
  "success_event": "net_fulfilled_featured_apple_unit",
  "outcome_value_usd": "",
  "incentive_cost_usd": "",
  "secondary_metric": "late_gift_fulfillment_rate",
  "secondary_operator": "<=",
  "secondary_limit_pct": "6"
}
```

### 1.2 `dataset/output.csv` (0 rows) & `dataset/sample_output.csv` (37 rows)

Exact column order required for submission:
`case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`

Observed JSON keys in `sample_output.csv`:
- `allocations_json`: `ad_variant_id`, `scope` (`{"scope_id": "..."}`), `allocation_usd`
- `decision_metrics_json`: `ad_variant_id`, `scope`, `primary` (`name`, `value`, `unit`, `status`), `secondary` (`name`, `value`, `unit`, `status`, `operator`, `limit`, `meets_limit`, plus optional `numerator`/`denominator` in some samples), optional `spend_usd`, `qualifying_outcomes`
- `creative_recommendations_json`: `ad_variant_id` (nullable), `element`, `proposed_change`, optional `reference`, `reason`, `source_id`
- `comparisons_json`: `status` (`analyzed` | `proposed`), `comparison_id` (nullable for proposed), `arms`, `varied`, `held_fixed`, `finding` (analyzed), `decision_rule` (proposed), optional `estimated_cost_usd`, `available_for_test_usd`, `fits_budget`, `fits_deadline`
- `evidence_refs_json`: `source_id`, `detail`

---

## 2. SQLite Databases

### 2.1 `dataset/ads.sqlite` — Table `ads` (221 rows)
- **PK**: `ad_id`
- **Unique**: `(campaign_id, ad_id)`
- **Check**: `ad_source IN ('campaign', 'peer')`

| Column | SQLite Type | Nullable | Nulls / Empty | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `ad_id` | TEXT | NO (PK) | 0 / 0 | 221 | Unique ad creative variant ID (`ad_01`..). Maps to `ad_variant_id` in output. |
| `campaign_id` | TEXT | NO | 0 / 0 | 30 | Associated client campaign (`campaign_01`..`campaign_30`), even for `peer` ads (links peer examples to the relevant client campaign). |
| `ad_copy` | TEXT | YES | 3 / 0 | 168 | Primary caption / body copy text shown to users. Contains legitimate UTF-8 emojis and curly quotes (57 non-ASCII rows, 0 mojibake). Keep verbatim for citations. |
| `cta` | TEXT | YES | 18 / 0 | 19 | Call-to-action button label (e.g., `Shop Now`, `Shop now`, `Install Now`, `Learn More`, `Download`). Case variation exists (`Shop Now` vs `Shop now`, `Learn More` vs `Learn more`). |
| `media_path` | TEXT | NO (default `''`) | 0 / 8 | 81 | Relative path(s) under `dataset/` to `.jpg` or `.mp4` assets. **8 text-only ads** have `''` (7 Fanout, 1 Starbucks `ad_12`). **6 carousel ads** (3 CHAGEE, 3 DailyObjects) store **newline-separated (`\n`) lists of image paths** (3 or 8 images). Splitting on `\n` resolves 100% of paths to all 88 files in `dataset/media/`. |
| `ad_source` | TEXT | NO | 0 / 0 | 2 | `'campaign'` (207 rows) vs `'peer'` (14 rows across 10 competitor brands). |
| `brand` | TEXT | NO | 0 / 0 | 40 | Brand name (30 client brands + 10 peer brands: Best Buy, Dunkin’, Lindt, Google Pixel, Ford Pro UK, Meesho, New Balance, Gong cha Vietnam, Square, Anker soundcore). |

**Example Record**:
```json
{"ad_id": "ad_28", "campaign_id": "campaign_06", "ad_copy": "Bring four eligible phones and see whether your household qualifies for the advertised AT&T unlimited plan. Review the terms before transferring your numbers.", "cta": "Shop Now", "media_path": "media/att/bring-your-phone-still-1448495016928983.jpg", "ad_source": "campaign", "brand": "AT&T"}
```

---

### 2.2 `dataset/case_scopes.sqlite` — Table `case_scopes` (1,239 rows)
- **PK**: `scope_id`
- **Check**: `(case_id IS NOT NULL AND eligible IS NOT NULL) OR (case_id IS NULL AND eligible IS NULL AND max_spend_usd IS NULL)`

| Column | SQLite Type | Nullable | Nulls / Zeros | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `scope_id` | TEXT | NO (PK) | 0 / 0 | 1,239 | Unique market/audience/placement slice ID. |
| `case_id` | TEXT | YES | 45 / 0 | 537 | Client request ID (`case_*`). `NULL` for all 45 peer scopes (100% of peer deliveries use `case_id IS NULL` scopes). |
| `country` | TEXT | NO | 0 / 0 | 20 | ISO-2 country code (`US`, `GB`, `IN`, `KR`, `SG`, `FR`, `DE`, `NL`, `IE`, `SE`, etc.). |
| `region` | TEXT | YES | 0 / 0 | 63 | Sub-national region/city/market (e.g., `Boston`, `Seattle`, `Northeast`, `Nashik`, `Greater London`). |
| `audience` | TEXT | NO | 0 / 0 | 225 | Target audience description. May contain inline hints like `"Preferred language: Marathi"` or `"Open prospecting outside the assigned eligibility cohort"`. |
| `platform` | TEXT | NO | 0 / 0 | 6 | Ad platform: `Facebook`, `Instagram`, `Fanout`, `LinkedIn`, `Google Ads`, `YouTube`. |
| `channel` | TEXT | NO | 0 / 0 | 16 | Placement/surface: `facebook_feed`, `instagram_feed`, `instagram_reels`, `instagram_stories`, `youtube_in_feed`, `linkedin_feed`, `google_display`, `workspace_prompt`, etc. |
| `device` | TEXT | YES | 0 / 0 | 3 | `mobile`, `desktop`, `tablet`. |
| `os` | TEXT | YES | 0 / 0 | 8 | `iOS`, `Android`, `web`, `iPadOS`, `macOS`, `Windows`, `Linux`, `ChromeOS`. |
| `language` | TEXT | YES | 2 / 0 | 24 | Audience language setting (BCP-47-like: `en-US`, `en-IN`, `mr-IN`, `ko-KR`, `fr-FR`, `en`, etc.). Keep separate from ad-copy language. |
| `age_band` | TEXT | YES | 0 / 0 | 20 | Audience age range (e.g., `18+`, `25–44`, `18-24`; mix of en-dash `–` and ASCII hyphen `-`). |
| `eligible` | INTEGER | YES | 45 / 468 | 2 (`0`, `1`) | `1` = eligible for funding (726 rows); `0` = ineligible (468 rows, all have `max_spend_usd IS NULL`); `NULL` = peer scope (45 rows). |
| `max_spend_usd` | REAL | YES | 593 / 29 | 58 | Scope-level USD cap (`>= 0`). Among 726 `eligible=1` rows: **617 positive**, **29 zero** (`0.0`), **80 NULL** (no scope-level cap below request budget). Note: 3 `eligible=0` scopes have 0 deliveries (`scope_210`, `scope_243`, `scope_1457`). |

**Example Record**:
```json
{"scope_id": "scope_02", "case_id": "case_06", "country": "US", "region": "United States", "audience": "platform engineering leads", "platform": "Facebook", "channel": "facebook_feed", "device": "mobile", "os": "iOS", "language": "en-US", "age_band": "18+", "eligible": 1, "max_spend_usd": 74.0}
```

---

### 2.3 `dataset/delivery_report.sqlite` — Table `delivery_report` (2,155 rows)
- **PK**: `delivery_id`
- **Checks**: `impressions >= 0`, `clicks >= 0`, `interactions >= 0`, `video_starts >= 0`, `spend_usd >= 0`

| Column | SQLite Type | Nullable | Nulls / Zeros | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `delivery_id` | TEXT | NO (PK) | 0 / 0 | 2,155 | Unique historical delivery flight record (2,110 client, 45 peer). |
| `scope_id` | TEXT (FK) | NO | 0 / 0 | 1,236 | Joins to `case_scopes.scope_id` (0 orphans). |
| `ad_id` | TEXT (FK) | NO | 0 / 0 | 221 | Joins to `ads.ad_id` (0 orphans). |
| `delivery_date` | TEXT | NO | 0 / 0 | 344 | ISO date (`2025-02-18`..`2026-12-09`) when delivery ran (0 rows `> as_of`). |
| `impressions` | INTEGER | NO | 0 / 0 | 1,976 | Total ad impressions served (all `> 0`). |
| `clicks` | INTEGER | NO | 0 / 0 | 1,360 | Total clicks (`clicks <= impressions` for 100% of rows). |
| `interactions` | INTEGER | YES | 0 / 0 | 1,449 | Total interactions (`interactions >= clicks` for 100% of rows). |
| `video_starts` | INTEGER | YES | 1,252 / 0 | 758 | Video playback starts (`NULL` for static image and text-only ads; `video_starts <= impressions` for 100% of rows). |
| `spend_usd` | REAL | NO | 0 / 0 | 962 | Historical spend in USD for this delivery (all `> 0`). |

**Multi-delivery / Duplicate Pattern**:
- 10 `(scope_id, ad_id, delivery_date)` combinations have **2 distinct `delivery_id`s** (`case_412`, `case_107`, `case_457`, `case_449`, `case_161`, `case_565`, `case_58`, `case_355`, `case_638`, `case_639`). Every single one is an A/B test treatment arm (`arm_02`) split into two distinct deliveries (e.g., a 60%/40% spend split with different impressions/clicks/spend). They are **not** exact duplicates; they require pooling analysis per `ab_tests.assignment_method`.

**Example Record**:
```json
{"delivery_id": "delivery_01", "scope_id": "scope_110", "delivery_date": "2026-05-26", "impressions": 6400, "clicks": 168, "interactions": 245, "video_starts": 1040, "spend_usd": 72.0, "ad_id": "ad_13"}
```

---

### 2.4 `dataset/outcome_reports.sqlite` — Table `outcome_reports` (4,571 rows)
- **PK**: `report_id`
- **Unique**: `(delivery_id, event, reported_on)`
- **Check**: `stage IN ('funnel','outcome')`, `count >= 0`, `settles_on IS NULL OR (count IS NULL AND settles_on >= reported_on)`

| Column | SQLite Type | Nullable | Nulls / Zeros | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `report_id` | TEXT | NO (PK) | 0 / 0 | 4,571 | Unique report snapshot ID (`outcome-report_*`). Used as `source_id` in `evidence_refs_json`. |
| `delivery_id` | TEXT (FK) | NO | 0 / 0 | 2,155 | Joins to `delivery_report.delivery_id` (100% of deliveries have >=1 row; 0 orphans). |
| `event` | TEXT | NO | 0 / 0 | 82 | Funnel or qualifying outcome event name (e.g., `attributed_new_install`, `first_fulfilled_attributed_app_order`). |
| `stage` | TEXT | NO | 0 / 0 | 2 | `'funnel'` (2,289 rows) or `'outcome'` (2,282 rows). At most 1 distinct `stage='outcome'` event per `delivery_id`; 134 deliveries have >1 `stage='funnel'` event (e.g., `outbound_click`, `dashboard_display_count`, `landing_page_session`). |
| `count` | INTEGER | YES | 62 / 40 | 861 | Event count. `NULL` (62 rows) indicates pending/unsettled (`settles_on IS NOT NULL`). `0` (40 rows) indicates a confirmed measured zero. |
| `reported_on` | TEXT | NO | 0 / 0 | 492 | Snapshot publication date (`2025-02-19`..`2026-12-22`). **54 rows have `reported_on > as_of`** (cutoff trap). |
| `settles_on` | TEXT | YES | 4,509 / 0 | 57 | Expected settlement date when `count IS NULL` (62 rows). |
| `measurement_definition` | TEXT | YES | 4,049 / 0 | 166 | Populated on 522 rows (90 peer, 432 campaign): describes peer measurement comparability, non-comparable funnel-only extracts (e.g., `outbound_click` over a past window), or signed post-return/audit reconciliation notes replacing earlier cumulative snapshots. |

**Multi-Snapshot Pattern**:
- 167 `(delivery_id, event)` pairs have >1 `reported_on` row: 62 `pending -> settled` transitions and 105 `numeric -> revised numeric` reconciliations (e.g., `outcome-report_1651` count=228 on `2026-03-16` superseded by `outcome-report_1654` count=108 on `2026-03-18`). Always use the latest snapshot `<= as_of`; never sum snapshots.

**Example Records**:
```json
{"report_id": "outcome-report_02", "delivery_id": "delivery_01", "event": "first_fulfilled_attributed_app_order", "stage": "outcome", "count": 12, "reported_on": "2026-05-29", "settles_on": null, "measurement_definition": null}
{"report_id": "outcome-report_1654", "delivery_id": "delivery_825", "event": "retained_eligible_fold8_switcher_order", "stage": "outcome", "count": 108, "reported_on": "2026-03-18", "settles_on": null, "measurement_definition": "Signed review replacing the cumulative snapshot. Exclusions include existing Samsung household, wrong featured device, or later return."}
```

---

### 2.5 `dataset/secondary_reports.sqlite` — Table `secondary_reports` (2,193 rows)
- **PK**: `report_id`
- **Unique**: `(delivery_id, metric, reported_on)`
- **Checks**: `numerator BETWEEN 0 AND denominator`, `denominator >= 0`, `window_days >= 0`, `numerator IS NULL OR denominator IS NOT NULL`, `settles_on IS NULL OR (numerator IS NULL AND settles_on >= reported_on)`

| Column | SQLite Type | Nullable | Nulls / Zeros | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `report_id` | TEXT | NO (PK) | 0 / 0 | 2,193 | Unique secondary report ID (`secondary-report_*`). Used as `source_id` in `evidence_refs_json`. |
| `delivery_id` | TEXT (FK) | NO | 0 / 0 | 2,096 | Joins to `delivery_report.delivery_id` (0 orphans). 59 deliveries have no secondary report: 17 peer deliveries + 42 campaign deliveries (all 42 are in `eligible=0` reference/extract scopes). |
| `metric` | TEXT | NO | 0 / 0 | 61 | Secondary metric name. 20 deliveries have 2 distinct metrics (standard rate + audit share); always match `request.secondary_metric`. |
| `numerator` | INTEGER | YES | 77 / 95 | 117 | Event count in numerator. `NULL` (77 rows) when pending (`settles_on IS NOT NULL`); `0` (95 rows) is a confirmed zero rate (`0%`). |
| `denominator` | INTEGER | YES | 0 / 0 | 617 | Reviewed cohort count (all `> 0` in current data; still guard `denominator == 0` -> `undefined`). |
| `window_days` | INTEGER | NO | 0 / 0 | 7 (`2`..`8`) | Review/observation window length in days. Across all rows with `numerator IS NOT NULL`, `(reported_on - delivery_date) >= window_days` holds (0 immature non-null rows). |
| `reported_on` | TEXT | NO | 0 / 0 | 431 | Snapshot publication date (`2025-02-21`..`2026-12-25`). **71 rows have `reported_on > as_of`** (cutoff trap). |
| `settles_on` | TEXT | YES | 2,116 / 0 | 39 | Expected settlement date when `numerator IS NULL` (77 rows). |

**Multi-Snapshot Pattern**:
- 76 `(delivery_id, metric)` pairs have >1 snapshot. Includes both `pending -> settled` AND `numeric -> pending reconciliation -> settled` (e.g., `case_189` `delivery_947`: `2026-11-09` `85/98` -> `2026-11-12` `NULL/98` pending until `2026-11-18` -> `2026-11-18` `85/98`). Always take `MAX(reported_on)` where `reported_on <= as_of`.

**Example Records**:
```json
{"report_id": "secondary-report_02", "delivery_id": "delivery_02", "metric": "seven_day_uninstall_rate", "numerator": 1, "denominator": 25, "window_days": 7, "reported_on": "2026-06-03", "settles_on": null}
{"report_id": "secondary-report_04", "delivery_id": "delivery_04", "metric": "seven_day_uninstall_rate", "numerator": null, "denominator": 28, "window_days": 7, "reported_on": "2026-06-05", "settles_on": "2026-06-08"}
```

---

### 2.6 `dataset/ad_limits.sqlite` — Table `ad_limits` (792 rows)
- **PK**: `limit_id`
- **Checks**: `max_spend_usd >= 0`, `remaining_capacity >= 0`, `max_spend_usd IS NOT NULL OR remaining_capacity IS NOT NULL`

| Column | SQLite Type | Nullable | Nulls / Zeros | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `limit_id` | TEXT | NO (PK) | 0 / 0 | 792 | Unique limit/clearance record ID (`ad-limit_*`). Cite in `evidence_refs_json`. |
| `scope_id` | TEXT (FK) | NO | 0 / 0 | 324 | Joins to `case_scopes.scope_id` (0 orphans). |
| `ad_id` | TEXT (FK) | NO | 0 / 0 | 94 | Joins to `ads.ad_id` (0 orphans). |
| `max_spend_usd` | REAL | YES | 0 / 21 | 76 | Ad-by-scope spend cap in USD (never null in current data; 21 rows have `0.0` blocking the ad). |
| `remaining_capacity` | INTEGER | YES | 774 / 17 | 2 (`0`, `12`) | Remaining fulfillment units. `0` on 17 rows (all also have `max_spend_usd = 0.0`); `12` on 1 sample row (`ad-limit_01`, `case_01`). |
| `effective_on` | TEXT | NO | 0 / 0 | 155 | Date the limit/clearance takes effect (`2026-01-08`..`2026-12-21`). **184 rows have `effective_on > as_of`**: 116 also have `reported_on > as_of`, and 68 have `reported_on <= as_of` but `effective_on > decision_deadline` (future "Next release" notes). |
| `reported_on` | TEXT | NO | 0 / 0 | 141 | Publication date (`2026-01-08`..`2026-12-17`). **116 rows have `reported_on > as_of`** (cutoff trap). |
| `reason` | TEXT | NO | 0 / 0 | 263 | Operational note carrying critical structured terms: spend clearance, indivisible block price (`"No partial placement"`), per-ad signed contribution (`"Contribution is $9.20..."`), test quotes/pacing/review days, or creative/artwork/CTA/video-window clearance rules. |

**Multi-Row Pattern**:
- 194 `(scope_id, ad_id)` pairs have >1 row (typically: earlier superseded provisional draft -> active signed clearance with `reported_on <= as_of` and `effective_on <= as_of` -> future next-release revision).

**Example Record**:
```json
{"limit_id": "ad-limit_01", "scope_id": "scope_110", "ad_id": "ad_12", "max_spend_usd": 55.0, "remaining_capacity": 12, "effective_on": "2026-06-05", "reported_on": "2026-06-05", "reason": "Boston operations cleared up to $55 of additional spend for this placement and variant."}
```

---

### 2.7 `dataset/ab_tests.sqlite` — Table `ab_tests` (210 rows, 98 comparisons)
- **PK**: `(comparison_id, arm_id, delivery_id)`

| Column | SQLite Type | Nullable | Nulls / Empty | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `comparison_id` | TEXT | NO (PK1) | 0 / 0 | 98 | Unique completed comparison ID (`ab-test_*`). 84 comparisons have 2 rows (1 delivery/arm); 14 comparisons have 3 rows (`arm_01` has 1 delivery, `arm_02` spans 2 deliveries). |
| `arm_id` | TEXT | NO (PK2) | 0 / 0 | 2 (`arm_01`, `arm_02`) | Control (`arm_01`) vs Treatment (`arm_02`). Every comparison has exactly 2 distinct arms. |
| `delivery_id` | TEXT (FK) | NO (PK3) | 0 / 0 | 210 | Joins to `delivery_report.delivery_id` (0 orphans; 1:1 per row). |
| `assignment_method` | TEXT | NO | 0 / 0 | 195 | Describes randomization / roster audit. **Critical**: 36 rows do not contain `"random"` — includes both reconciled multi-delivery rosters (poolable, e.g. `ab-test_412`) and confounded/refill/unreconciled batches (non-poolable / non-isolating, e.g. `ab-test_52`, `ab-test_219`). |
| `changed_element` | TEXT | NO | 0 / 0 | 126 | Describes what differed between arms (single isolated change vs multiple confounded changes like flavor + cup composition, or deferred to ad catalog & playback window). |
| `held_fixed` | TEXT | NO | 0 / 0 | 118 | Lists dimensions held constant across arms (audience, placement, copy, CTA, offer, dates, spend). |
| `reported_on` | TEXT | NO | 0 / 0 | 66 | Publication date (`2025-07-28`..`2026-12-17`). 0 rows have `reported_on > as_of`. |

**Example Record**:
```json
{"comparison_id": "ab-test_01", "arm_id": "arm_01", "delivery_id": "delivery_01", "assignment_method": "Arm A drew its control group at random from “new eligible iPhone customers”. Starbucks ran this ad in Boston on 2026-05-26.", "changed_element": "This is the Starbucks control in Boston. The caption opens with “On a tight break? Order in the Starbucks app and choose a pickup time at a participating store.” The button reads “Install Now”. Arm B contains the change. The attachment changed from video to text only.", "held_fixed": "Both arms shared copy, CTA label, offer, audience, placement, delivery dates, and total arm spend. The Starbucks control ran on Facebook feed in Boston on 2026-05-26.", "reported_on": "2026-06-03"}
```

---

### 2.8 `dataset/video_segment_metrics.sqlite` — Table `video_segment_metrics` (594 rows, 270 deliveries)
- **PK**: `segment_report_id`
- **Checks**: `segment_start_ms >= 0`, `segment_end_ms > segment_start_ms`, `playbacks_at_start >= 0`, `playbacks_at_end BETWEEN 0 AND playbacks_at_start`, `cta_clicks >= 0`

| Column | SQLite Type | Nullable | Nulls / Zeros | Distinct | Meaning & Patterns |
|---|---|---|---|---|---|
| `segment_report_id` | TEXT | NO (PK) | 0 / 0 | 594 | Unique video segment report ID (`video-segment_*`). |
| `delivery_id` | TEXT (FK) | NO | 0 / 0 | 270 | Joins to `delivery_report.delivery_id` (0 orphans). |
| `segment_start_ms` | INTEGER | NO | 0 / 246 | 79 | Segment start in milliseconds from **0 ms of the original linked video**. Note: some deliveries begin at `> 0 ms` (e.g., `delivery_2016` in `case_126` starts at `6300 ms` and ends at `11500 ms`), proving which cropped/trimmed portion of the master video actually played! |
| `segment_end_ms` | INTEGER | NO | 0 / 0 | 110 | Segment end in milliseconds from the start of the original linked video. |
| `playbacks_at_start` | INTEGER | NO | 0 / 0 | 433 | Viewers still watching at `segment_start_ms`. |
| `playbacks_at_end` | INTEGER | NO | 0 / 0 | 411 | Viewers still watching at `segment_end_ms` (`<= playbacks_at_start`). |
| `cta_clicks` | INTEGER | YES | 0 / 27 | 86 | CTA clicks recorded during this timestamp window (used to compute CTA clicks per 100 playbacks at segment start, e.g., `case_34`). |
| `reported_on` | TEXT | NO | 0 / 0 | 60 | Publication date (`2026-02-05`..`2026-12-12`). 0 rows have `reported_on > as_of`. |

**Example Record**:
```json
{"segment_report_id": "video-segment_01", "delivery_id": "delivery_03", "segment_start_ms": 0, "segment_end_ms": 3000, "playbacks_at_start": 1180, "playbacks_at_end": 690, "cta_clicks": 14, "reported_on": "2026-05-28"}
```

---

## 3. Summary of Data Hygiene & Intentional Trap Findings (Preview for Phase 0.5)

- **Zero orphan keys** across all 8 SQLite files and all 537 requests.
- **Zero impossible delivery values** (`clicks <= impressions`, `interactions >= clicks`, `video_starts <= impressions`, `impressions > 0`, `spend_usd > 0`, `denominator > 0`, `outcome <= funnel`).
- **Zero mojibake** in text columns (valid UTF-8 punctuation and emojis present; preserve verbatim for citations).
- **Confirmed intentional challenge traps**:
  1. **Post-`as_of` records**: 54 `outcome_reports`, 71 `secondary_reports`, 116 `ad_limits` rows have `reported_on > as_of`.
  2. **Future-effective `ad_limits`**: 68 rows have `reported_on <= as_of` but `effective_on > decision_deadline` ("Next release" clearances).
  3. **Pending snapshots superseding earlier numeric snapshots**: e.g. `case_189` (`delivery_947`).
  4. **Cumulative outcome snapshots replaced by signed reviews**: 105 `(delivery_id, event)` pairs with downward/revised numeric snapshots.
  5. **Non-comparable peer deliveries (45)** and **non-comparable past campaign extracts** (42 `eligible=0` campaign deliveries with funnel-only `outbound_click` / `landing_page_session` / `engagement_interaction` and no secondary report, e.g. `case_142` `delivery_2039`).
  6. **Confounded / non-poolable multi-delivery A/B arms**: e.g. `ab-test_52` (`delivery_623` in ineligible refill scope with repeat shoppers), `ab-test_219` (automatic audience expansion).
  7. **Same master video, different playback window**: e.g. `case_126` (`delivery_2015` `0–5200 ms` vs `delivery_2016` `6300–11500 ms`).
  8. **Creative/artwork/CTA clearance gates in `ad_limits.reason`**: e.g. `case_52`, `case_103`, `case_126`.

# Data Quality Report — Phase 0.5

Generated reproducibly by `code/agent/cleaning.py` from immutable read-only inputs in `dataset/`.

## 1. Cleaned Layer Row Counts & Quarantine Summary

| Clean Table | Row Count | Notes |
|---|---:|---|
| `requests_clean` | 537 | 500 scored + 37 sample (0 overlap) |
| `campaign_briefs_clean` | 30 | 30/30 briefs parsed verbatim |
| `ads_clean` | 221 | 207 campaign + 14 peer; 100% media verified on disk |
| `case_scopes_clean` | 1239 | 1,194 client + 45 peer scopes |
| `delivery_report_clean` | 2155 | 2,110 client + 45 peer; multi-delivery rows preserved |
| `outcome_reports_clean` | 4571 | All snapshots retained; cutoff enforced at query time |
| `secondary_reports_clean` | 2193 | All snapshots retained; cutoff enforced at query time |
| `ad_limits_clean` | 792 | All temporal clearances retained; structured terms parsed |
| `video_segment_metrics_clean` | 594 | Anchored to original linked video (0 ms) |
| `ab_test_arms_clean` | 210 | Row-level arm-to-delivery assignments |
| `ab_tests_clean` | 98 | Comparison-level isolation & poolability classifications |
| `peer_benchmarks_clean` | 45 | Peer deliveries with measurement definitions |
| `quarantine` | 0 | Rows quarantined for integrity/impossible-value failures |

### Quarantine Breakdown
- **0 rows quarantined** across all 8 SQLite databases, 2 request CSVs, 30 briefs, and 88 media files (0 orphan keys, 0 malformed ISO dates, 0 impossible metric values, 0 missing assets).

## 2. Cleaning & Normalization Rules Applied

| Table | Column(s) | Rule | Rows Affected | Before Example | After Example |
|---|---|---|---:|---|---|
| `campaign_briefs` | `raw_markdown` | Parse 30 campaign brief Markdown files into structured fields (title, goal, primary_metric, qualifying_outcome, total_budget_usd, testing_allowance_usd, deadline) while retaining raw_markdown. | 30 | dataset/campaign_briefs/ikea.md (Markdown) | campaign_01: total_budget_usd=600.0 |
| `requests` | `budget_usd, outcome_value_usd, incentive_cost_usd, secondary_limit_pct` | Parse numeric string columns into typed floats (*_num) preserving blank->NULL vs 0 and retaining raw strings. | 537 | budget_usd='125', outcome_value_usd='' | budget_usd_num=125.0, outcome_value_usd_num=None |
| `requests` | `question` | Deterministically parse explicit rules from question text: shared caps (with dates), embedded per-ad signed contributions, indivisible-block rule, test prices/deadlines, and worst-case cohort uncertainty bounds. | 52 | case_36: 'signed contribution terms ... are $22 per qualifying unit for ad_09 and $25 for ad_11' | [{"effective_on":"2026-12-15","ad_id":"ad_09","contribution_usd":22.0},{"effective_on":"2026-12-15","ad_id":"ad_11","contribution_usd":25.0}] |
| `ads` | `media_path` | Split newline-separated carousel paths into media_paths_json, classify media_type, and verify file existence on disk under dataset/. | 6 | ad_103: 'media/chagee/...-01.jpg\nmedia/chagee/...-02.jpg\nmedia/chagee/...-03.jpg' | media_type="carousel_images", media_count=3, all_media_exist_on_disk=1 |
| `ads` | `ad_copy` | Check broken copy encodings with ftfy (keep raw ad_copy verbatim for citations) and tag ad_copy_language separately from case_scopes.language. | 221 | ad_188 (Marathi Devanagari copy) vs ad_71 (English copy) | ftfy_fixes=0; ad_copy_language counts={'en': 212, 'missing': 3, 'vi': 1, 'mr': 1, 'te': 3, 'es': 1} |
| `ads` | `cta` | Normalize CTA casing into cta_norm while retaining cta_raw (resolves 'Shop Now' vs 'Shop now', 'Learn More' vs 'Learn more'). | 203 | 'Shop Now' / 'Shop now' | cta_norm='shop now' |
| `case_scopes` | `case_id, language, age_band, max_spend_usd` | Tag scope_type ('client' vs 'peer'), normalize audience_language_norm (kept separate from ad_copy_language), normalize en-dash in age_band_norm, and flag NULL/0 max_spend_usd on eligible scopes. | 34 | scope_01: age_band='25\u201344', language='ko-KR' | age_band_norm='25-44', audience_language_norm='ko', scope_type='client' |
| `delivery_report` | `impressions, clicks, spend_usd, (scope_id, ad_id)` | Validate referential integrity and impossible values (clicks<=impressions, interactions>=clicks, video_starts<=impressions, spend>=0); tag client vs peer and preserve 20 multi-delivery (scope_id, ad_id) rows for A/B pooling analysis. | 20 | (scope_135, ad_146) -> delivery_536 & delivery_537 | Preserved both rows with is_multi_delivery_scope_ad=1 (0 rows dropped) |
| `outcome_reports` | `reported_on, count, measurement_definition` | Preserve all snapshots (never delete post-as_of or sum snapshots), number snapshots by (delivery_id, event, reported_on), flag reported_after_as_of, preserve NULL (pending) vs 0 (measured zero), and classify measurement_definition comparability. | 336 | delivery_825: outcome-report_1651 (228 on 2026-03-16) & outcome-report_1654 (108 on 2026-03-18) | snapshot_seq=1/2 & 2/2, definition_category='signed_review_replacement'; post-as_of flagged=54 |
| `secondary_reports` | `numerator, denominator, window_days, reported_on, settles_on` | Recompute rate_pct_computed from raw counts (NULL when pending or zero denominator; preserve 0% measured zero), flag open windows and pending snapshots that supersede prior numeric snapshots (e.g. case_189), and flag post-as_of without deletion. | 2193 | delivery_947 (case_189): 85/98 on 2026-11-09 -> NULL/98 pending on 2026-11-12 | supersedes_prior_numeric_with_pending=1, post_as_of=71 |
| `ad_limits` | `effective_on, reported_on, max_spend_usd, remaining_capacity, reason` | Preserve all temporal limit snapshots; flag post-cutoff (reported_on>as_of) and future-release (effective_on>as_of); deterministically parse indivisible block prices, signed contributions, creative-clearance flags, and test slot quotes while keeping raw reason verbatim. | 792 | ad-limit_737: 'Signed account finance terms for this full $135 booking. Contribution is $9.20...' | parsed=56, note_only=736, uncertain=0 |
| `video_segment_metrics` | `segment_start_ms, segment_end_ms, playbacks_at_start, cta_clicks` | Anchor every segment to original video 0ms, compute delivery-level playback window bounds [min_start_ms, max_end_ms], flag cropped/trimmed cuts starting >0ms, and compute retention_rate and cta_clicks_per_100_starts. | 594 | delivery_2016 (case_126): segments 6300-7963, 7963-9991, 9991-11500 ms | delivery_window=[6300, 11500], delivery_starts_at_zero=0 (24 deliveries start >0ms) |
| `ab_tests` | `assignment_method, changed_element, held_fixed (+ joined ads & video_segment_metrics)` | Classify all 98 comparisons as isolating vs non-isolating (cross-checking actual copy/CTA/media/video-window diffs) and classify 14 multi-delivery arms as poolable vs non_poolable. | 98 | ab-test_112 (changed copy+CTA), ab-test_52 (ineligible refill with repeat shoppers) | isolating=45, non_isolating=53; poolable=9, non_poolable=5 |

## 3. Suspected Intentional Challenge Traps (Flagged, NOT Deleted)

All rows below are **retained** in `code/cleaned/cleaned.sqlite` so cutoff and eligibility rules remain auditable and query-time reproducible:

| Trap Category | Count | Concrete Handling Rule |
|---|---:|---|
| Post-`as_of` `outcome_reports` (`reported_on > as_of`) | 54 | Exclude at query time via `reported_on <= as_of`. |
| Post-`as_of` `secondary_reports` (`reported_on > as_of`) | 71 | Exclude at query time via `reported_on <= as_of`. |
| Post-`as_of` `ad_limits` (`reported_on > as_of`) | 116 | Exclude at query time via `reported_on <= as_of`. |
| Future-effective `ad_limits` (`reported_on <= as_of < effective_on`) | 68 | Visible as upcoming release note only; NOT active cap for today's booking. |
| Pending secondary snapshot superseding an earlier numeric snapshot | 1 | Select `MAX(reported_on)` <= `as_of` without dropping NULLs (e.g., `case_189` `delivery_947`). |
| Cumulative outcome snapshots replaced by signed reviews | 42 | Select latest `reported_on <= as_of`; never sum snapshots (e.g., `delivery_825`: 228 -> 108). |
| Non-comparable past campaign extracts / dashboard placeholders | 140 | Flagged via `is_non_comparable_extract=1`; never use as qualifying-outcome benchmark (e.g., `case_142` `delivery_2039`). |
| Peer benchmark deliveries (`ad_source='peer'`) | 45 | Use as performance benchmark ONLY when goal, audience, and window match request; otherwise creative ideas only. |
| Non-isolating A/B comparisons (confounded elements or assignment) | 53 | Compare whole ads only; do NOT credit a single creative element. |
| Non-poolable multi-delivery A/B treatment arms | 5 | Do NOT pool across scopes/unlinked refill batches (e.g., `ab-test_52`, `ab-test_219`, `ab-test_541`, `ab-test_596`, `ab-test_58`). |
| Trimmed/cropped master video deliveries (`delivery_starts_at_zero=0`) | 24 | Anchor timestamps to original 0 ms video and check played bounds `[delivery_window_start_ms, delivery_window_end_ms]` (e.g., `case_126`). |
| `ad_limits.reason` creative/artwork/CTA clearance gates | 143 | Evaluate in Phase 3 creative inspection before funding (`case_52`, `case_103`, `case_126`, `case_638`, `case_639`). |
| `ad_limits.reason` with `parse_status='uncertain'` | 0 | Never invent parsed values; inspect raw `reason`. |
| Eligible scopes with `max_spend_usd = 0.0` | 29 | Effectively blocks funding ($0 cap). |
| Eligible scopes with `max_spend_usd IS NULL` | 80 | No additional scope-level cap; still enforce request budget & active `ad_limits`. |
| Non-English `case_scopes.language` running English `ad_copy_language` | 83 | Keep `ad_copy_language` and `audience_language_raw` strictly separate. |

## 4. A/B Test Isolation & Pooling Breakdown (98 Comparisons)

- **Isolating comparisons:** 45 / 98
- **Non-isolating comparisons:** 53 / 98
- **Multi-delivery poolability:** `poolable` = 9, `non_poolable` = 5, `na_single_delivery` = 84

### Non-Poolable Multi-Delivery Comparisons

| `comparison_id` | `case_id` | Reason |
|---|---|---|
| `ab-test_219` | `case_219` | deliveries span different scopes; includes ineligible scope; assignment audit flags overlap, unlinked refill, audience expansion, or open reconciliation |
| `ab-test_52` | `case_52` | deliveries span different scopes; includes ineligible scope; assignment audit flags overlap, unlinked refill, audience expansion, or open reconciliation |
| `ab-test_541` | `case_541` | deliveries span different scopes; includes ineligible scope; assignment audit flags overlap, unlinked refill, audience expansion, or open reconciliation |
| `ab-test_58` | `case_58` | assignment audit flags overlap, unlinked refill, audience expansion, or open reconciliation |
| `ab-test_596` | `case_596` | deliveries span different scopes; includes ineligible scope; assignment audit flags overlap, unlinked refill, audience expansion, or open reconciliation |

## 5. `ad_limits.reason` Structured Parsing Coverage

- `parsed` (indivisible block price, signed contribution, or test slot quote): 56
- `note_only` (standard clearance / stock / creative note): 736
- `uncertain` (unrecognized monetary pattern; preserved verbatim without guessing): 0

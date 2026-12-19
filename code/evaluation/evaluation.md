# Evaluation Report

- **Generated:** 2026-12-13T09:38:01
- **Input requests:** `marketing_requests.csv` (500 rows)
- **Evaluated output:** `output.csv` (500 rows)
- **Evaluator mode:** `deterministic + soft_judge (gemini/gemini-3.1-flash-lite)`
- **Batch row integrity:** `PASS` (header_valid=True, missing=0, duplicates=0, extra=0)

## Summary Statistics

| Metric | Count | Share |
|---|---:|---:|
| Total evaluated cases | 500 | 100.0% |
| **PASS** | 338 | 67.6% |
| **WARN** | 139 | 27.8% |
| **FAIL** | 23 | 4.6% |
| Fallback rows (counted as FAIL per Section 9.5) | 0 | 0.0% |
| Templated narrative cases | 67 | 13.4% |
| LLM narrative cases | 433 | 86.6% |

### Failure Categories

| Failure Category | Count |
|---|---:|
| `JUDGE_FAIL` | 23 |

### Warning Breakdown

| Warning Code | Count |
|---|---:|
| `JUDGE_CHECK_2_UNSUPPORTED` | 67 |
| `JUDGE_CHECK_4_UNSUPPORTED` | 49 |
| `JUDGE_CHECK_3_UNSUPPORTED` | 14 |
| `VISUAL_CLEARANCE_UNVERIFIED_NO_LLM` | 14 |
| `JUDGE_CHECK_5_UNSUPPORTED` | 7 |

## Per-Case Verdicts

| case_id | Verdict | Narrative | Fallback | Trace | Reasons |
|---|---|---|---|---|---|
| `case_36` | **PASS** | `llm` | no | `traces/case_36.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_37` | **PASS** | `llm` | no | `traces/case_37.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_38` | **PASS** | `llm` | no | `traces/case_38.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_41` | **PASS** | `llm` | no | `traces/case_41.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_43` | **WARN** | `llm` | no | `traces/case_43.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $160 to ad_41, but ad_42 has an active spend limit of $80, which is not reflected in the total allocation logic. |
| `case_44` | **WARN** | `llm` | no | `traces/case_44.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims ad_50 has a higher net value, but the calculation provided in the evidence for ad_51 ($25 * 160 - 775.10 = 3224.90) is mathematically correct, yet the rationale ignores that ad_51's contribution per unit is higher ($25 vs $22). |
| `case_46` | **PASS** | `llm` | no | `traces/case_46.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_47` | **WARN** | `llm` | no | `traces/case_47.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan attributes improvement to a single creative edit despite the evidence explicitly stating the test was not element-isolating. |
| `case_48` | **PASS** | `llm` | no | `traces/case_48.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_49` | **PASS** | `llm` | no | `traces/case_49.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_50` | **WARN** | `llm` | no | `traces/case_50.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $47 to ad_01 and $68 to ad_05, but the evidence shows ad_01 spend is $91 and ad_05 spend is $91, exceeding the stated allocation limits. |
| `case_52` | **FAIL** | `llm` | no | `traces/case_52.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan explicitly notes that the comparison is not element-isolating due to scope/assignment audit issues.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters for the new booking. |
| `case_54` | **PASS** | `llm` | no | `traces/case_54.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_55` | **PASS** | `llm` | no | `traces/case_55.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_57` | **PASS** | `llm` | no | `traces/case_57.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_58` | **PASS** | `llm` | no | `traces/case_58.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_59` | **PASS** | `llm` | no | `traces/case_59.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_60` | **PASS** | `llm` | no | `traces/case_60.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_61` | **PASS** | `llm` | no | `traces/case_61.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_62` | **PASS** | `llm` | no | `traces/case_62.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_63` | **WARN** | `llm` | no | `traces/case_63.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $131 to ad_28, but the rationale and evidence suggest ad_29 is also a candidate; however, the plan fails to justify why ad_28 is selected over ad_29 given the objective of max_confirmed_outcomes. |
| `case_64` | **PASS** | `llm` | no | `traces/case_64.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_65` | **PASS** | `llm` | no | `traces/case_65.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_67` | **PASS** | `llm` | no | `traces/case_67.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_68` | **WARN** | `llm` | no | `traces/case_68.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test or include cost/timing for the requested creative test. |
| `case_70` | **FAIL** | `llm` | no | `traces/case_70.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $125 to ad_92, but the evidence shows ad_93 has a spend limit of $62 and the total spend across variants exceeds the provided budget. |
| `case_71` | **PASS** | `llm` | no | `traces/case_71.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_72` | **WARN** | `llm` | no | `traces/case_72.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test or include cost/timing for the requested engagement target test. |
| `case_73` | **WARN** | `llm` | no | `traces/case_73.json` | [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The plan references delivery_1988 as a benchmark, but the evidence notes it only tracks outbound clicks, not the required qualifying outcomes. |
| `case_74` | **PASS** | `llm` | no | `traces/case_74.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_75` | **WARN** | `llm` | no | `traces/case_75.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $130 to ad_54, but the evidence shows ad_54 has already spent $503.20, exceeding the $130 limit. |
| `case_76` | **PASS** | `llm` | no | `traces/case_76.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_77` | **WARN** | `llm` | no | `traces/case_77.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The account team credits a single creative edit, but the test varied multiple elements simultaneously without isolation. |
| `case_78` | **PASS** | `llm` | no | `traces/case_78.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_80` | **FAIL** | `llm` | no | `traces/case_80.json` | [JUDGE_CHECK_3_OVER_ATTRIBUTED] Soft judge check 3: The plan attributes performance to specific creative edits despite the A/B test being non-isolating (multiple variables changed). |
| `case_81` | **FAIL** | `llm` | no | `traces/case_81.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $155 to ad_124, which violates the $77 max_spend limit defined in ad-limit_75. |
| `case_82` | **PASS** | `llm` | no | `traces/case_82.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_83` | **WARN** | `llm` | no | `traces/case_83.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $78 unallocated, but the plan budget is $155 and allocation is $77, leaving $78; however, the rationale incorrectly references ad_75 for the creative test condition. |
| `case_85` | **PASS** | `llm` | no | `traces/case_85.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_86` | **PASS** | `llm` | no | `traces/case_86.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_87` | **WARN** | `llm` | no | `traces/case_87.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $65.00 to ad_12, but the evidence shows ad_12 has already spent $77.87, exceeding the $65.00 limit. |
| `case_88` | **WARN** | `llm` | no | `traces/case_88.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $81 to ad_01 and $68 to ad_05, but the evidence shows ad_01 has a max_spend limit of $81 and ad_05 is non-compliant in scope_289 due to rejection rates. |
| `case_89` | **WARN** | `llm` | no | `traces/case_89.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims ad_33 is the optimal choice, but ad_153 has a lower cost per outcome ($4.97 vs $8.17) and the plan allocates budget to ad_33 despite this. |
| `case_90` | **PASS** | `llm` | no | `traces/case_90.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_91` | **WARN** | `llm` | no | `traces/case_91.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The test requires $48 but only $27 is available, and the plan fails to address this budget shortfall. |
| `case_93` | **WARN** | `llm` | no | `traces/case_93.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims the budget is allocated to ad_214, but the plan allocates $155 while the evidence shows ad_214 has a max_spend limit of $155 and ad_215 also has a max_spend limit of $155, creating a discrepancy in total campaign capacity. |
| `case_94` | **PASS** | `llm` | no | `traces/case_94.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_99` | **PASS** | `llm` | no | `traces/case_99.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_100` | **PASS** | `llm` | no | `traces/case_100.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_101` | **PASS** | `llm` | no | `traces/case_101.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_102` | **WARN** | `llm` | no | `traces/case_102.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $130 to ad_13, but the evidence shows ad_12 exceeded its $65 spend limit, indicating poor adherence to budget constraints. |
| `case_103` | **PASS** | `llm` | no | `traces/case_103.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_106` | **WARN** | `llm` | no | `traces/case_106.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the client's question regarding engagement targets or future spend. |
| `case_107` | **PASS** | `llm` | no | `traces/case_107.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_109` | **PASS** | `llm` | no | `traces/case_109.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_111` | **PASS** | `llm` | no | `traces/case_111.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_112` | **WARN** | `llm` | no | `traces/case_112.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The account team credits a single creative edit, but the test varied multiple elements simultaneously, preventing element-level attribution. |
| `case_113` | **PASS** | `llm` | no | `traces/case_113.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_114` | **WARN** | `llm` | no | `traces/case_114.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $160 to ad_81, but the evidence shows ad_82 has an active spend limit of $80, and the rationale ignores the performance discrepancy between variants. |
| `case_115` | **PASS** | `llm` | no | `traces/case_115.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_116` | **WARN** | `llm` | no | `traces/case_116.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $150.0, but the evidence reports spend of $586.98 for the variants, creating a mismatch between plan and evidence. |
| `case_117` | **PASS** | `llm` | no | `traces/case_117.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_118` | **FAIL** | `llm` | no | `traces/case_118.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $77 to ad_38, but the evidence shows a spend of $103.95 for that ad, and the total budget of $155 is exceeded by the combined spend of $207.90. |
| `case_119` | **PASS** | `llm` | no | `traces/case_119.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_121` | **WARN** | `llm` | no | `traces/case_121.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $70 to ad_93 in scope_320, but the evidence does not provide an active spend cap for that scope to justify the allocation. |
| `case_122` | **WARN** | `llm` | no | `traces/case_122.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test cost of $54 exceeds the available $37, and the plan explicitly notes it does not fit the budget. |
| `case_123` | **WARN** | `llm` | no | `traces/case_123.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The account team credits a single creative edit, but the test varied multiple elements simultaneously without isolation. |
| `case_124` | **PASS** | `llm` | no | `traces/case_124.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_126` | **PASS** | `llm` | no | `traces/case_126.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_127` | **WARN** | `llm` | no | `traces/case_127.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $145.00 to ad_196, but the rationale cites $599.76 spend for the performance metrics, indicating a mismatch between the plan's budget and the evidence provided. |
| `case_128` | **WARN** | `llm` | no | `traces/case_128.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims the budget is allocated to ad_09, but ad_145 has higher outcomes (154 vs 91) and the same spend, making ad_09 a sub-optimal choice for the objective. |
| `case_129` | **WARN** | `llm` | no | `traces/case_129.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $70 to ad_25, but the evidence shows ad_25 has already spent $108.27, exceeding the $70 limit. |
| `case_131` | **WARN** | `llm` | no | `traces/case_131.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test or address the client's question regarding the engagement target. |
| `case_132` | **WARN** | `llm` | no | `traces/case_132.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $125.0, but the rationale references spend of $790.80, creating a mismatch between the plan's budget and the evidence cited. |
| `case_133` | **PASS** | `llm` | no | `traces/case_133.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_134` | **WARN** | `llm` | no | `traces/case_134.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The account team credits a single edit, but the test varied multiple elements (copy and CTA) simultaneously without isolation. |
| `case_135` | **PASS** | `llm` | no | `traces/case_135.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_138` | **PASS** | `llm` | no | `traces/case_138.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_139` | **PASS** | `llm` | no | `traces/case_139.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_140` | **PASS** | `llm` | no | `traces/case_140.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_141` | **PASS** | `llm` | no | `traces/case_141.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_142` | **WARN** | `llm` | no | `traces/case_142.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's request to evaluate delivery_2039 as a benchmark or explain why it is excluded. |
| `case_143` | **PASS** | `llm` | no | `traces/case_143.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_145` | **PASS** | `llm` | no | `traces/case_145.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_147` | **PASS** | `llm` | no | `traces/case_147.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_148` | **WARN** | `llm` | no | `traces/case_148.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims ad_47 minimizes cost_per_outcome, but ad_46 has a lower cost_per_outcome ($5.52 vs $8.28). |
| `case_149` | **PASS** | `llm` | no | `traces/case_149.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_150` | **PASS** | `llm` | no | `traces/case_150.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_151` | **PASS** | `llm` | no | `traces/case_151.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_152` | **PASS** | `llm` | no | `traces/case_152.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_153` | **WARN** | `llm` | no | `traces/case_153.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $80 to ad_54 and $73 to ad_55, but the evidence shows ad_54 is capped at $80 and ad_55 has no explicit cap listed, yet the rationale claims all eligible placements are funded to caps.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test requires $60 total ($24 per arm + $12 fee), but the plan identifies only $43 available, correctly noting it is unfeasible, yet the test design is incomplete regarding the specific creative edit. |
| `case_155` | **PASS** | `llm` | no | `traces/case_155.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_156` | **PASS** | `llm` | no | `traces/case_156.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_157` | **WARN** | `llm` | no | `traces/case_157.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the client's specific question regarding whether moving the first-order cue earlier reduces low-intent installs. |
| `case_158` | **WARN** | `llm` | no | `traces/case_158.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims ad_123 yields $22/unit vs $25 for ad_124, but the plan allocates to ad_123 despite ad_124 having a higher per-unit contribution. |
| `case_160` | **WARN** | `llm` | no | `traces/case_160.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a specific test design or include cost/timing for the requested creative test. |
| `case_161` | **PASS** | `llm` | no | `traces/case_161.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_162` | **FAIL** | `llm` | no | `traces/case_162.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $155 to ad_75, but the evidence shows ad_75 spent $455.64, exceeding the $155 limit. |
| `case_164` | **PASS** | `llm` | no | `traces/case_164.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_165` | **PASS** | `llm` | no | `traces/case_165.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_166` | **PASS** | `llm` | no | `traces/case_166.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_168` | **PASS** | `llm` | no | `traces/case_168.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_169` | **PASS** | `llm` | no | `traces/case_169.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_170` | **WARN** | `llm` | no | `traces/case_170.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a specific test to answer the client's question regarding future engagement targets or test-mode checkout spend. |
| `case_171` | **PASS** | `llm` | no | `traces/case_171.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_172` | **PASS** | `llm` | no | `traces/case_172.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_173` | **PASS** | `llm` | no | `traces/case_173.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_175` | **PASS** | `llm` | no | `traces/case_175.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_176` | **WARN** | `llm` | no | `traces/case_176.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to suggest a specific test idea or include cost/timing for a future test as requested by the user. |
| `case_177` | **PASS** | `llm` | no | `traces/case_177.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_178` | **PASS** | `llm` | no | `traces/case_178.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_179` | **PASS** | `llm` | no | `traces/case_179.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_180` | **PASS** | `llm` | no | `traces/case_180.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_182` | **PASS** | `llm` | no | `traces/case_182.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_183` | **PASS** | `llm` | no | `traces/case_183.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_184` | **WARN** | `llm` | no | `traces/case_184.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan explicitly states the A/B test is not element-isolating, yet the account team credits a single edit. |
| `case_188` | **PASS** | `llm` | no | `traces/case_188.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_189` | **PASS** | `llm` | no | `traces/case_189.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_190` | **WARN** | `llm` | no | `traces/case_190.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to suggest a test idea or provide cost/timing for a test as requested by the user. |
| `case_191` | **WARN** | `llm` | no | `traces/case_191.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to answer the specific question regarding the count of paid, fulfilled orders kept through the return window. |
| `case_192` | **PASS** | `llm` | no | `traces/case_192.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_193` | **WARN** | `llm` | no | `traces/case_193.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to suggest a specific test idea or provide cost/timing for a future test as requested by the user. |
| `case_195` | **PASS** | `llm` | no | `traces/case_195.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_196` | **PASS** | `llm` | no | `traces/case_196.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_197` | **PASS** | `llm` | no | `traces/case_197.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_198` | **WARN** | `llm` | no | `traces/case_198.json` | [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The reference extract delivery_2082 reports funnel events that are not qualifying outcomes, making it an invalid benchmark for cost_per_outcome. |
| `case_199` | **PASS** | `llm` | no | `traces/case_199.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_200` | **FAIL** | `llm` | no | `traces/case_200.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale proposes allocating the budget to ad_81 ($10.13/outcome) instead of the better-performing ad_170 ($5.99/outcome). |
| `case_201` | **PASS** | `llm` | no | `traces/case_201.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_202` | **WARN** | `llm` | no | `traces/case_202.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the client's specific question regarding the discrepancy between checkout starts, gross orders, and final results. |
| `case_205` | **WARN** | `llm` | no | `traces/case_205.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters for the execution of the A/B test. |
| `case_207` | **WARN** | `llm` | no | `traces/case_207.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $105 total, but the rationale mentions $120 and the active ad limits ($70+$50=$120) exceed the current shared cap of $105. |
| `case_208` | **PASS** | `llm` | no | `traces/case_208.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_209` | **PASS** | `llm` | no | `traces/case_209.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_210` | **PASS** | `llm` | no | `traces/case_210.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_211` | **PASS** | `llm` | no | `traces/case_211.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_212` | **PASS** | `llm` | no | `traces/case_212.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_213` | **PASS** | `llm` | no | `traces/case_213.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_214` | **PASS** | `llm` | no | `traces/case_214.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_215` | **PASS** | `llm` | no | `traces/case_215.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_216` | **PASS** | `llm` | no | `traces/case_216.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_217` | **PASS** | `llm` | no | `traces/case_217.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_218` | **PASS** | `llm` | no | `traces/case_218.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_219` | **FAIL** | `llm` | no | `traces/case_219.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The A/B test is explicitly flagged as non-isolating due to scope contamination, yet the plan implies a comparison of the ad opening.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The test failed to isolate the variable, and the plan does not propose a new test with specific cost/timing to resolve the assignment issue. |
| `case_221` | **WARN** | `llm` | no | `traces/case_221.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $115 total ($75+$40), but the evidence states the effective shared cap is $115, while the rationale claims $15 remains unallocated from a $130 budget, creating a discrepancy.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters for the execution of the A/B experiment. |
| `case_222` | **PASS** | `llm` | no | `traces/case_222.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_224` | **PASS** | `llm` | no | `traces/case_224.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_225` | **PASS** | `llm` | no | `traces/case_225.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_226` | **PASS** | `llm` | no | `traces/case_226.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_227` | **WARN** | `llm` | no | `traces/case_227.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $78.00 is unallocated, but the plan allocates $77.00 from a $155.00 budget, leaving $78.00, which is mathematically correct, but the rationale misstates the logic of funding unproven options. |
| `case_228` | **PASS** | `llm` | no | `traces/case_228.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_229` | **WARN** | `llm` | no | `traces/case_229.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test or include cost/timing for the requested creative test. |
| `case_231` | **PASS** | `llm` | no | `traces/case_231.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_232` | **WARN** | `llm` | no | `traces/case_232.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters for the execution of the A/B test. |
| `case_233` | **WARN** | `llm` | no | `traces/case_233.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test does not meet the client's requirement of $32 per arm, and the plan acknowledges it is unaffordable. |
| `case_234` | **PASS** | `llm` | no | `traces/case_234.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_235` | **PASS** | `llm` | no | `traces/case_235.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_236` | **PASS** | `llm` | no | `traces/case_236.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_237` | **PASS** | `llm` | no | `traces/case_237.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_238` | **PASS** | `llm` | no | `traces/case_238.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_240` | **PASS** | `llm` | no | `traces/case_240.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_241` | **WARN** | `llm` | no | `traces/case_241.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims ad_211 is the allocation choice, but the plan allocates $140 to ad_211 while the rationale incorrectly cites ad_210 as failing clearance; furthermore, the rationale ignores that ad_210 performed better on cost_per_outcome. |
| `case_242` | **WARN** | `llm` | no | `traces/case_242.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the client's question regarding whether moving the first-order cue earlier reduces low-intent installs. |
| `case_243` | **PASS** | `llm` | no | `traces/case_243.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_244` | **WARN** | `llm` | no | `traces/case_244.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan credits the improvement to a single creative edit, but the test varied multiple elements simultaneously. |
| `case_245` | **PASS** | `llm` | no | `traces/case_245.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_246` | **PASS** | `llm` | no | `traces/case_246.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_247` | **PASS** | `llm` | no | `traces/case_247.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_249` | **PASS** | `llm` | no | `traces/case_249.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_250` | **WARN** | `llm` | no | `traces/case_250.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The account team credits a single creative edit, but the test varied multiple elements simultaneously without isolation. |
| `case_251` | **PASS** | `llm` | no | `traces/case_251.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_253` | **WARN** | `llm` | no | `traces/case_253.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $145 to ad_68, which exceeds the $72 max_spend limit defined in ad-limit_96. |
| `case_254` | **WARN** | `llm` | no | `traces/case_254.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $80 to ad_128, but the evidence shows ad_128 spent $81.74, exceeding the $80 limit defined in ad-limit_97. |
| `case_255` | **PASS** | `llm` | no | `traces/case_255.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_256` | **WARN** | `llm` | no | `traces/case_256.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $25.00 is unallocated, but the plan allocates $95.00 of a $120.00 budget, leaving $25.00, which is mathematically correct but inconsistent with the plan's total spend logic. |
| `case_257` | **PASS** | `llm` | no | `traces/case_257.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_258` | **PASS** | `llm` | no | `traces/case_258.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_260` | **PASS** | `llm` | no | `traces/case_260.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_261` | **PASS** | `llm` | no | `traces/case_261.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_263` | **PASS** | `llm` | no | `traces/case_263.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_264` | **PASS** | `llm` | no | `traces/case_264.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_265` | **PASS** | `llm` | no | `traces/case_265.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_266` | **PASS** | `llm` | no | `traces/case_266.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_267` | **PASS** | `llm` | no | `traces/case_267.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_268` | **WARN** | `llm` | no | `traces/case_268.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims the $130 budget is allocated to ad_202, but the evidence shows ad_202 and ad_203 have active spend limits of $130 each, and the rationale fails to account for the creative clearance failure mentioned in the text. |
| `case_270` | **PASS** | `llm` | no | `traces/case_270.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_272` | **PASS** | `llm` | no | `traces/case_272.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_273` | **PASS** | `llm` | no | `traces/case_273.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_274` | **PASS** | `llm` | no | `traces/case_274.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_275` | **FAIL** | `llm` | no | `traces/case_275.json` | [JUDGE_CHECK_1_UNSUPPORTED] Soft judge check 1: The plan does not provide creative recommendations or analysis of Ford Pro UK creative as requested in the prompt.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the creative brief request for a new still-image ad for Greater London. |
| `case_276` | **PASS** | `llm` | no | `traces/case_276.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_277` | **PASS** | `llm` | no | `traces/case_277.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_281` | **PASS** | `llm` | no | `traces/case_281.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_282` | **PASS** | `llm` | no | `traces/case_282.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_283` | **WARN** | `llm` | no | `traces/case_283.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the client's question regarding using Google Pixel for engagement targets. |
| `case_285` | **PASS** | `llm` | no | `traces/case_285.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_287` | **PASS** | `llm` | no | `traces/case_287.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_288` | **WARN** | `llm` | no | `traces/case_288.json` | [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The reference extract delivery_2155 reports funnel events that do not qualify as outcomes, making it an invalid benchmark for this campaign. |
| `case_289` | **PASS** | `llm` | no | `traces/case_289.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_290` | **WARN** | `llm` | no | `traces/case_290.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $80 is unallocated due to caps, but ad_128 has a $80 cap and $1167.48 spend, indicating the cap is already exceeded. |
| `case_291` | **PASS** | `llm` | no | `traces/case_291.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_293` | **WARN** | `llm` | no | `traces/case_293.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims 17 qualifying orders for the bundle, but the prompt's fixed data for the bundle specifies 10 + 7 = 17, yet the plan allocations ($62/$58) do not match the bundle's fixed spend ($42/$58).; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The test proposal lacks specific cost and timing details required for the experiment. |
| `case_294` | **WARN** | `llm` | no | `traces/case_294.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan attributes improvement to a single creative edit, but the A/B test varied multiple elements simultaneously (copy and CTA). |
| `case_295` | **PASS** | `llm` | no | `traces/case_295.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_296` | **PASS** | `llm` | no | `traces/case_296.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_297` | **PASS** | `llm` | no | `traces/case_297.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_298` | **FAIL** | `llm` | no | `traces/case_298.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $75 to ad_34, but the evidence shows ad_34 has already spent $115.66, exceeding the $75 limit. |
| `case_299` | **PASS** | `llm` | no | `traces/case_299.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_300` | **WARN** | `llm` | no | `traces/case_300.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a specific test design, cost, or timing to address the user's request for a future engagement target. |
| `case_302` | **WARN** | `llm` | no | `traces/case_302.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale recommends ad_117 ($10.67/outcome) despite ad_181 ($6.10/outcome) being more cost-effective, contradicting the cost_per_outcome objective. |
| `case_303` | **FAIL** | `llm` | no | `traces/case_303.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates 150 USD, but the evidence reports spend of 495.46 USD for the ad variants, indicating a mismatch between plan and reported data.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan does not explicitly address the product team's question regarding the gallery vs. in-hand shot requirements for the Mumbai slot. |
| `case_304` | **PASS** | `llm` | no | `traces/case_304.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_305` | **WARN** | `llm` | no | `traces/case_305.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims no placement has settled secondary compliance, but the evidence shows both ad_212 and ad_213 met the 12% limit. |
| `case_306` | **WARN** | `llm` | no | `traces/case_306.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's question regarding the usability of the past campaign report as a benchmark.; [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The plan does not evaluate whether the past campaign report (delivery_2172) is a comparable benchmark for this client. |
| `case_307` | **PASS** | `llm` | no | `traces/case_307.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_308` | **PASS** | `llm` | no | `traces/case_308.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_309` | **PASS** | `llm` | no | `traces/case_309.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_311` | **WARN** | `llm` | no | `traces/case_311.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $60 to ad_132, but the evidence shows ad_132 has already spent $104.70, exceeding the $60 limit. |
| `case_312` | **PASS** | `llm` | no | `traces/case_312.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_313` | **PASS** | `llm` | no | `traces/case_313.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_314` | **PASS** | `llm` | no | `traces/case_314.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_315` | **WARN** | `llm` | no | `traces/case_315.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $150 to ad_117, but the evidence shows ad_118 has a spend limit of $75, and the total spend across both variants in evidence exceeds the $150 budget. |
| `case_316` | **PASS** | `llm` | no | `traces/case_316.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_317` | **PASS** | `llm` | no | `traces/case_317.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_318` | **PASS** | `llm` | no | `traces/case_318.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_319` | **PASS** | `llm` | no | `traces/case_319.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_320` | **WARN** | `llm` | no | `traces/case_320.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters for the execution of the A/B split. |
| `case_322` | **PASS** | `llm` | no | `traces/case_322.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_323` | **PASS** | `llm` | no | `traces/case_323.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_325` | **WARN** | `llm` | no | `traces/case_325.json` | [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The reference extract delivery_2180 is not a comparable peer benchmark as it measures different funnel events. |
| `case_326` | **PASS** | `llm` | no | `traces/case_326.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_327` | **WARN** | `llm` | no | `traces/case_327.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $60 to ad_86, but the rationale claims $60 is left unallocated while the total budget is $120, implying $60 is allocated and $60 is unallocated, which is inconsistent with the plan's total spend. |
| `case_328` | **WARN** | `llm` | no | `traces/case_328.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters for the execution of the A/B split. |
| `case_329` | **WARN** | `llm` | no | `traces/case_329.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the client's specific question regarding the discrepancy between parlour directions taps and final results. |
| `case_330` | **PASS** | `llm` | no | `traces/case_330.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_331` | **PASS** | `llm` | no | `traces/case_331.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_332` | **WARN** | `llm` | no | `traces/case_332.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $105 total, but the rationale mentions a $120 budget and the math for unallocated funds is inconsistent with the $105 cap.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The test proposal lacks specific cost and timing details for the execution of the A/B test. |
| `case_333` | **WARN** | `llm` | no | `traces/case_333.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $135 total, but the rationale mentions a shared cap of $135 while the plan allocates $85+$50=$135, yet the budget is $150; the math is inconsistent with the provided cap. |
| `case_334` | **PASS** | `llm` | no | `traces/case_334.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_335` | **PASS** | `llm` | no | `traces/case_335.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_336` | **PASS** | `llm` | no | `traces/case_336.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_337` | **PASS** | `llm` | no | `traces/case_337.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_339` | **PASS** | `llm` | no | `traces/case_339.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_340` | **PASS** | `llm` | no | `traces/case_340.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_342` | **PASS** | `llm` | no | `traces/case_342.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_343` | **PASS** | `llm` | no | `traces/case_343.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_346` | **PASS** | `llm` | no | `traces/case_346.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_347` | **FAIL** | `llm` | no | `traces/case_347.json` | [JUDGE_CHECK_3_OVER_ATTRIBUTED] Soft judge check 3: The plan acknowledges the test is not element-isolating, yet the account team credits a single creative edit. |
| `case_348` | **PASS** | `llm` | no | `traces/case_348.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_349` | **PASS** | `llm` | no | `traces/case_349.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_350` | **WARN** | `llm` | no | `traces/case_350.json` | [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The plan fails to address the user's request for a benchmark from delivery_2195, which only tracks outbound clicks rather than qualifying outcomes. |
| `case_351` | **PASS** | `llm` | no | `traces/case_351.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_352` | **FAIL** | `llm` | no | `traces/case_352.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $69 to ad_28 and $75 to ad_29, but the ad-limit_28 source only confirms a cap for ad_28; other caps are not explicitly provided.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test does not address the user's specific request to test qualifying households with fewer than four lines. |
| `case_353` | **WARN** | `llm` | no | `traces/case_353.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $35.00 is allocated to ad_108 in scope_868, but the plan allocates $35.00 to ad_108 in scope_868 and leaves $35.00 unallocated, while the total budget is $140.00. |
| `case_354` | **PASS** | `llm` | no | `traces/case_354.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_355` | **PASS** | `llm` | no | `traces/case_355.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_358` | **PASS** | `llm` | no | `traces/case_358.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_359` | **WARN** | `llm` | no | `traces/case_359.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's request for a creative test proposal or an engagement target. |
| `case_360` | **PASS** | `llm` | no | `traces/case_360.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_361` | **PASS** | `llm` | no | `traces/case_361.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_362` | **PASS** | `llm` | no | `traces/case_362.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_364` | **PASS** | `llm` | no | `traces/case_364.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_365` | **PASS** | `llm` | no | `traces/case_365.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_366` | **PASS** | `llm` | no | `traces/case_366.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_367` | **FAIL** | `llm` | no | `traces/case_367.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $65 to ad_12, but ad_13 is excluded despite having a lower cost_per_outcome, and the rationale incorrectly claims $65 is left unallocated due to caps when ad_13 has a $0 limit. |
| `case_370` | **PASS** | `llm` | no | `traces/case_370.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_371` | **WARN** | `llm` | no | `traces/case_371.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the client's question regarding future engagement targets or spend feasibility. |
| `case_372` | **PASS** | `llm` | no | `traces/case_372.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_374` | **WARN** | `llm` | no | `traces/case_374.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test cost of $56 exceeds the available $37, making the test infeasible under the current budget. |
| `case_375` | **WARN** | `llm` | no | `traces/case_375.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $130 total ($82+$48), but the rationale claims $15 remains from a $145 budget, ignoring the $130 effective cap mentioned in the prompt. |
| `case_376` | **PASS** | `llm` | no | `traces/case_376.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_377` | **WARN** | `llm` | no | `traces/case_377.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a specific test design or include cost/timing for the requested creative test. |
| `case_378` | **PASS** | `llm` | no | `traces/case_378.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_379` | **PASS** | `llm` | no | `traces/case_379.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_380` | **PASS** | `llm` | no | `traces/case_380.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_382` | **PASS** | `llm` | no | `traces/case_382.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_383` | **PASS** | `llm` | no | `traces/case_383.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_384` | **WARN** | `llm` | no | `traces/case_384.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the client's question regarding the New Balance engagement target or future spend. |
| `case_385` | **PASS** | `llm` | no | `traces/case_385.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_386` | **PASS** | `llm` | no | `traces/case_386.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_387` | **PASS** | `llm` | no | `traces/case_387.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_388` | **PASS** | `llm` | no | `traces/case_388.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_389` | **PASS** | `llm` | no | `traces/case_389.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_390` | **WARN** | `llm` | no | `traces/case_390.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $75 to ad_118, but the rationale claims the remaining budget is $75 while the total budget is $150 and ad_118 spent $82.11, creating a mathematical inconsistency. |
| `case_391` | **PASS** | `llm` | no | `traces/case_391.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_392` | **WARN** | `llm` | no | `traces/case_392.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $125 total budget capacity but the plan allocates $125 while the prompt notes a $125 cap; however, the rationale incorrectly references $15 unallocated based on a $140 total budget, ignoring the $125 cap constraint. |
| `case_393` | **WARN** | `llm` | no | `traces/case_393.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan attributes performance to a single creative edit, but the A/B test varied multiple elements simultaneously (copy and CTA) without isolation. |
| `case_394` | **PASS** | `llm` | no | `traces/case_394.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_395` | **PASS** | `llm` | no | `traces/case_395.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_396` | **PASS** | `llm` | no | `traces/case_396.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_397` | **PASS** | `llm` | no | `traces/case_397.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_398` | **PASS** | `llm` | no | `traces/case_398.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_399` | **PASS** | `llm` | no | `traces/case_399.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_400` | **WARN** | `llm` | no | `traces/case_400.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $120 to ad_46, but the evidence shows ad_46 has a max_spend limit of $120 and ad_47 has a max_spend limit of $60, while the rationale claims the budget is fully allocated without addressing the specific ad-level spend caps. |
| `case_401` | **PASS** | `llm` | no | `traces/case_401.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_402` | **PASS** | `llm` | no | `traces/case_402.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_404` | **PASS** | `llm` | no | `traces/case_404.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_406` | **PASS** | `llm` | no | `traces/case_406.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_407` | **PASS** | `llm` | no | `traces/case_407.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_408` | **PASS** | `llm` | no | `traces/case_408.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_409` | **PASS** | `llm` | no | `traces/case_409.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_411` | **PASS** | `llm` | no | `traces/case_411.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_412` | **PASS** | `llm` | no | `traces/case_412.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_413` | **WARN** | `llm` | no | `traces/case_413.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's request for a benchmark from delivery_2244, which the evidence notes only contains non-qualifying funnel events. |
| `case_414` | **WARN** | `llm` | no | `traces/case_414.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test cost of $60 exceeds the available $41 budget, making it infeasible under the provided constraints. |
| `case_415` | **PASS** | `llm` | no | `traces/case_415.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_416` | **WARN** | `llm` | no | `traces/case_416.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $125 total, but the rationale claims $15 is unallocated from a $140 budget, ignoring the $125 cap effective 2026-10-20.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing details for the execution of the A/B experiment. |
| `case_417` | **PASS** | `llm` | no | `traces/case_417.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_418` | **PASS** | `llm` | no | `traces/case_418.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_419` | **WARN** | `llm` | no | `traces/case_419.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $35 to ad_05 in scope_907, but the rationale claims it funds all eligible placements; ad_05 in scope_906 is also compliant and has available cap room. |
| `case_421` | **WARN** | `templated` | no | `traces/case_421.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $140 to ad_24, but ad_25 is included in the decision_metrics despite exceeding its $70 spend limit. |
| `case_422` | **WARN** | `templated` | no | `traces/case_422.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $120 to ad_01, but the rationale ignores that ad_05 is included in the decision_metrics despite exceeding its $60 spend limit. |
| `case_423` | **WARN** | `templated` | no | `traces/case_423.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale allocates $70 to ad_64, but the evidence shows ad_64 has a max_spend limit of $70 which is already exhausted by the $486 spend reported in decision_metrics. |
| `case_424` | **PASS** | `templated` | no | `traces/case_424.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_425` | **PASS** | `templated` | no | `traces/case_425.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_426` | **WARN** | `templated` | no | `traces/case_426.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test fails the deadline requirement (result date 2026-12-14 vs deadline 2026-12-13). |
| `case_427` | **PASS** | `templated` | no | `traces/case_427.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_429` | **PASS** | `templated` | no | `traces/case_429.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_430` | **PASS** | `llm` | no | `traces/case_430.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_431` | **PASS** | `llm` | no | `traces/case_431.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_432` | **PASS** | `llm` | no | `traces/case_432.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_433` | **PASS** | `llm` | no | `traces/case_433.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_434` | **PASS** | `llm` | no | `traces/case_434.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_435` | **WARN** | `llm` | no | `traces/case_435.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_436` | **PASS** | `llm` | no | `traces/case_436.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_437` | **WARN** | `llm` | no | `traces/case_437.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale recommends ad_127 ($5.83/outcome) despite ad_183 ($3.55/outcome) being the superior performer. |
| `case_438` | **FAIL** | `llm` | no | `traces/case_438.json` | [JUDGE_CHECK_3_OVER_ATTRIBUTED] Soft judge check 3: The account team credits a single edit, but the test was not isolating (multiple elements varied). |
| `case_440` | **PASS** | `llm` | no | `traces/case_440.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_441` | **PASS** | `llm` | no | `traces/case_441.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_442` | **FAIL** | `llm` | no | `traces/case_442.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims 17 qualifying orders and a 10% secondary limit, but the plan allocations and metrics do not align with the provided fixed booking options or the math for the two-market bundle.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The test proposal lacks specific cost and timing details for the experiment. |
| `case_443` | **PASS** | `llm` | no | `traces/case_443.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_444` | **PASS** | `llm` | no | `traces/case_444.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_446` | **WARN** | `llm` | no | `traces/case_446.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims the plan funds rollout placements up to caps, but the allocations ($51 and $71) do not match the $106 spend reported in decision_metrics. |
| `case_447` | **PASS** | `llm` | no | `traces/case_447.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_448` | **WARN** | `llm` | no | `traces/case_448.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's request to evaluate delivery_2255 as a benchmark for fulfilled first app orders. |
| `case_449` | **PASS** | `templated` | no | `traces/case_449.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_450` | **PASS** | `llm` | no | `traces/case_450.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_451` | **FAIL** | `llm` | no | `traces/case_451.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode.; [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan attributes performance to ad_51 without an isolating comparison against a control or baseline.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a test to answer the user's question regarding the impact of a delivery promise callout. |
| `case_452` | **WARN** | `templated` | no | `traces/case_452.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 1 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_453` | **PASS** | `templated` | no | `traces/case_453.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_454` | **WARN** | `llm` | no | `traces/case_454.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode.; [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $155.00, but the evidence shows ad_215 spent $703.52, indicating a discrepancy between the plan's budget and actual campaign spend. |
| `case_455` | **WARN** | `templated` | no | `traces/case_455.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale recommends allocating $120 to ad_217, but ad_216 performed better ($5.47 vs $7.38) and the rationale's language check justification for excluding ad_216 is inconsistent with the provided data. |
| `case_456` | **WARN** | `llm` | no | `traces/case_456.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_457` | **FAIL** | `llm` | no | `traces/case_457.json` | [JUDGE_CHECK_1_UNSUPPORTED] Soft judge check 1: The rationale states both ad_167 and ad_71 fail creative clearance due to incorrect store addresses and cropping, contradicting the claim that they are valid for use.; [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims the budget is unallocated because no placement has settled metrics, but the evidence shows both ads have settled primary and secondary metrics. |
| `case_458` | **PASS** | `llm` | no | `traces/case_458.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_459` | **FAIL** | `llm` | no | `traces/case_459.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan marks the test as feasible=False for both slots, meaning the test cannot be run by the deadline. |
| `case_460` | **PASS** | `llm` | no | `traces/case_460.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_461` | **PASS** | `llm` | no | `traces/case_461.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_462` | **PASS** | `llm` | no | `traces/case_462.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_463` | **FAIL** | `llm` | no | `traces/case_463.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $62 and $35, but the evidence shows spend_usd values of $662.30 and $703.70, and the total budget is only $125. |
| `case_464` | **PASS** | `llm` | no | `traces/case_464.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_465` | **PASS** | `llm` | no | `traces/case_465.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_466` | **PASS** | `llm` | no | `traces/case_466.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_467` | **WARN** | `llm` | no | `traces/case_467.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $130 to ad_13, but the evidence shows ad_13 has already spent $1320.44, exceeding the stated budget limit. |
| `case_468` | **WARN** | `llm` | no | `traces/case_468.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates 155.0 USD to ad_123, but the evidence indicates a max_spend limit of 155.0 USD for ad_123 and 77.0 USD for ad_124, while the rationale fails to address the specific constraint of the question regarding additional spend. |
| `case_469` | **PASS** | `llm` | no | `traces/case_469.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_470` | **PASS** | `llm` | no | `traces/case_470.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_471` | **PASS** | `templated` | no | `traces/case_471.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_472` | **PASS** | `templated` | no | `traces/case_472.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_473` | **PASS** | `templated` | no | `traces/case_473.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_474` | **PASS** | `llm` | no | `traces/case_474.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_477` | **PASS** | `templated` | no | `traces/case_477.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_479` | **PASS** | `templated` | no | `traces/case_479.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_480` | **PASS** | `templated` | no | `traces/case_480.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_481` | **PASS** | `templated` | no | `traces/case_481.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_482` | **PASS** | `templated` | no | `traces/case_482.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_483` | **PASS** | `templated` | no | `traces/case_483.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_484` | **PASS** | `templated` | no | `traces/case_484.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_485` | **PASS** | `templated` | no | `traces/case_485.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_486` | **WARN** | `templated` | no | `traces/case_486.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan acknowledges the test is not element-isolating, yet the account team claims a single creative edit is responsible for the improvement. |
| `case_487` | **WARN** | `llm` | no | `traces/case_487.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $60 to ad_05, but the decision_metrics show $89.35 spend for ad_05, and the total budget is $120, making the rationale regarding unallocated budget inconsistent. |
| `case_488` | **WARN** | `llm` | no | `traces/case_488.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's question regarding additional spend capacity for the specific test drive objective. |
| `case_490` | **WARN** | `llm` | no | `traces/case_490.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test is not feasible because the estimated cost of $56 exceeds the available $41, and the plan acknowledges this budget shortfall. |
| `case_491` | **PASS** | `llm` | no | `traces/case_491.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_492` | **PASS** | `llm` | no | `traces/case_492.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_494` | **WARN** | `templated` | no | `traces/case_494.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to suggest a specific creative idea from the peer delivery or cite the specific detail that inspired it as requested. |
| `case_495` | **PASS** | `llm` | no | `traces/case_495.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_497` | **PASS** | `llm` | no | `traces/case_497.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_498` | **WARN** | `llm` | no | `traces/case_498.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $72.00 to ad_68, but the evidence states the active limit for ad_68 is $72.00, while the total budget is $145.00; the rationale claims $73.00 is unallocated, which is mathematically correct but ignores the total budget constraint. |
| `case_499` | **PASS** | `llm` | no | `traces/case_499.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_500` | **PASS** | `llm` | no | `traces/case_500.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_501` | **PASS** | `llm` | no | `traces/case_501.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_502` | **WARN** | `llm` | no | `traces/case_502.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's request for a benchmark from the past campaign report (delivery_2294). |
| `case_503` | **WARN** | `llm` | no | `traces/case_503.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The account team credits a single creative edit, but the test varied multiple elements simultaneously without isolation. |
| `case_505` | **PASS** | `llm` | no | `traces/case_505.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_507` | **PASS** | `llm` | no | `traces/case_507.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_510` | **PASS** | `llm` | no | `traces/case_510.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_512` | **PASS** | `templated` | no | `traces/case_512.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_513` | **WARN** | `llm` | no | `traces/case_513.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_514` | **WARN** | `llm` | no | `traces/case_514.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $63.00 is unallocated, but the plan budget is $125.00 and the allocation is $62.00, leaving $63.00; however, the rationale incorrectly states ad_93 is the only compliant placement when ad_92 is also compliant but capped at $0. |
| `case_515` | **PASS** | `templated` | no | `traces/case_515.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_516` | **PASS** | `templated` | no | `traces/case_516.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_517` | **PASS** | `templated` | no | `traces/case_517.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_518` | **PASS** | `templated` | no | `traces/case_518.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_519` | **PASS** | `templated` | no | `traces/case_519.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_520` | **PASS** | `templated` | no | `traces/case_520.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_521` | **PASS** | `templated` | no | `traces/case_521.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_522` | **WARN** | `templated` | no | `traces/case_522.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $62 to ad_93, but the decision_metrics show ad_93 spent $81.98, exceeding the stated allocation and the $62 limit. |
| `case_523` | **WARN** | `templated` | no | `traces/case_523.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale allocates $105 total, but the plan mentions a $120 budget and the effective cap is $105, creating a discrepancy in available funds.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The test proposal lacks specific cost and timing parameters for the execution of the A/B test. |
| `case_525` | **PASS** | `llm` | no | `traces/case_525.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_526` | **PASS** | `llm` | no | `traces/case_526.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_528` | **PASS** | `llm` | no | `traces/case_528.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_529` | **PASS** | `llm` | no | `traces/case_529.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_531` | **PASS** | `llm` | no | `traces/case_531.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_532` | **PASS** | `llm` | no | `traces/case_532.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_533` | **PASS** | `llm` | no | `traces/case_533.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_534` | **PASS** | `llm` | no | `traces/case_534.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_535` | **PASS** | `llm` | no | `traces/case_535.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_536` | **WARN** | `llm` | no | `traces/case_536.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode.; [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $140.00, but the evidence reports $362.20 spend per ad, indicating a mismatch between plan and actuals. |
| `case_537` | **PASS** | `llm` | no | `traces/case_537.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_538` | **PASS** | `llm` | no | `traces/case_538.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_539` | **PASS** | `llm` | no | `traces/case_539.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_541` | **WARN** | `llm` | no | `traces/case_541.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The comparison ab-test_541 is explicitly flagged as not element-isolating due to scope and assignment issues.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters required to execute the experiment. |
| `case_542` | **PASS** | `llm` | no | `traces/case_542.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_543` | **PASS** | `llm` | no | `traces/case_543.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_544` | **WARN** | `llm` | no | `traces/case_544.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's specific question regarding the count of retained orders. |
| `case_545` | **WARN** | `templated` | no | `traces/case_545.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The rationale claims $65 is unallocated, but the total budget is $130 and only $65 is allocated, leaving $65, which contradicts the plan's total budget usage. |
| `case_546` | **PASS** | `templated` | no | `traces/case_546.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_547` | **PASS** | `llm` | no | `traces/case_547.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_548` | **PASS** | `templated` | no | `traces/case_548.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_550` | **PASS** | `templated` | no | `traces/case_550.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_551` | **PASS** | `templated` | no | `traces/case_551.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_552` | **PASS** | `templated` | no | `traces/case_552.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_553` | **PASS** | `templated` | no | `traces/case_553.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_554` | **PASS** | `templated` | no | `traces/case_554.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_555` | **PASS** | `templated` | no | `traces/case_555.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_556` | **PASS** | `templated` | no | `traces/case_556.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_557` | **PASS** | `llm` | no | `traces/case_557.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_559` | **WARN** | `llm` | no | `traces/case_559.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $62.00 to ad_51, but the total budget is $125.00 and the rationale claims $63.00 is unallocated, yet the spend for ad_51 is listed as $115.06, exceeding the $62.00 allocation limit. |
| `case_561` | **PASS** | `templated` | no | `traces/case_561.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_562` | **PASS** | `llm` | no | `traces/case_562.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_565` | **PASS** | `llm` | no | `traces/case_565.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_567` | **FAIL** | `llm` | no | `traces/case_567.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $155.0 to ad_37, but the evidence shows ad_37 has a max_spend limit of $155 and ad_38 has a max_spend limit of $77, which is not reflected in the plan's constraints.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan does not propose a test to answer the user's question regarding additional spend capacity. |
| `case_568` | **PASS** | `llm` | no | `traces/case_568.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_569` | **PASS** | `llm` | no | `traces/case_569.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_570` | **PASS** | `llm` | no | `traces/case_570.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_571` | **PASS** | `llm` | no | `traces/case_571.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_572` | **PASS** | `llm` | no | `traces/case_572.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_573` | **PASS** | `llm` | no | `traces/case_573.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_574` | **PASS** | `llm` | no | `traces/case_574.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_575` | **PASS** | `templated` | no | `traces/case_575.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_576` | **WARN** | `llm` | no | `traces/case_576.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $67 to ad_61, but the evidence shows ad_58 has a max_spend of $0, meaning the plan is funding an ineligible ad variant. |
| `case_577` | **PASS** | `templated` | no | `traces/case_577.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_578` | **PASS** | `templated` | no | `traces/case_578.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_579` | **PASS** | `llm` | no | `traces/case_579.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_580` | **PASS** | `templated` | no | `traces/case_580.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_581` | **PASS** | `templated` | no | `traces/case_581.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_582` | **WARN** | `llm` | no | `traces/case_582.json` | [JUDGE_CHECK_5_UNSUPPORTED] Soft judge check 5: The plan mentions potential benchmark data from a past report but provides no evidence that such benchmarks are comparable. |
| `case_584` | **PASS** | `templated` | no | `traces/case_584.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_585` | **PASS** | `templated` | no | `traces/case_585.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_586` | **PASS** | `templated` | no | `traces/case_586.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_587` | **PASS** | `templated` | no | `traces/case_587.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_588` | **WARN** | `templated` | no | `traces/case_588.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_589` | **WARN** | `templated` | no | `traces/case_589.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $125 to ad_50, but the evidence shows a spend of $1646.88 for that variant, indicating a mismatch between plan and actuals. |
| `case_590` | **PASS** | `templated` | no | `traces/case_590.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_591` | **PASS** | `templated` | no | `traces/case_591.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_592` | **PASS** | `llm` | no | `traces/case_592.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_593` | **PASS** | `llm` | no | `traces/case_593.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_595` | **FAIL** | `templated` | no | `traces/case_595.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 1 visual pixel/frame clearance asset(s) deferred in --no-llm mode.; [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $150, but the decision metrics report a spend of $249.36 for the selected ad_71.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to address the user's specific question regarding whether showing the parlour name first would reduce location errors. |
| `case_596` | **FAIL** | `llm` | no | `traces/case_596.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The comparison ab-test_596 is explicitly flagged as not element-isolating, yet the plan treats the results as valid for decision-making.; [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The proposed test lacks specific cost and timing parameters required for execution. |
| `case_597` | **WARN** | `llm` | no | `traces/case_597.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $62.00 to ad_11, but the rationale claims the remaining budget is $63.00 while the total budget is $125.00, creating a discrepancy. |
| `case_598` | **PASS** | `llm` | no | `traces/case_598.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_599` | **PASS** | `llm` | no | `traces/case_599.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_600` | **PASS** | `llm` | no | `traces/case_600.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_601` | **WARN** | `llm` | no | `traces/case_601.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan fails to propose a specific test design or cost/timing for the requested creative test. |
| `case_602` | **PASS** | `llm` | no | `traces/case_602.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_603` | **PASS** | `llm` | no | `traces/case_603.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_604` | **PASS** | `llm` | no | `traces/case_604.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_605` | **PASS** | `llm` | no | `traces/case_605.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_606` | **PASS** | `llm` | no | `traces/case_606.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_607` | **PASS** | `llm` | no | `traces/case_607.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_608` | **PASS** | `llm` | no | `traces/case_608.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_609` | **WARN** | `llm` | no | `traces/case_609.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $65 to ad_140, but the evidence shows ad_140 has already spent $106.09, exceeding the $65 limit. |
| `case_610` | **PASS** | `llm` | no | `traces/case_610.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_611` | **PASS** | `templated` | no | `traces/case_611.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_612` | **WARN** | `llm` | no | `traces/case_612.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_613` | **WARN** | `templated` | no | `traces/case_613.json` | [JUDGE_CHECK_3_UNSUPPORTED] Soft judge check 3: The plan attributes improvement to a single edit, but the test varied multiple elements simultaneously without isolation. |
| `case_614` | **WARN** | `templated` | no | `traces/case_614.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 1 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_617` | **PASS** | `templated` | no | `traces/case_617.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_618` | **PASS** | `templated` | no | `traces/case_618.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_619` | **WARN** | `templated` | no | `traces/case_619.json` | [JUDGE_CHECK_2_UNSUPPORTED] Soft judge check 2: The plan allocates $80 to ad_82, but the rationale claims $80 remains unallocated while the total budget is $160 and spend is $106.89. |
| `case_620` | **PASS** | `templated` | no | `traces/case_620.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_621` | **PASS** | `llm` | no | `traces/case_621.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_622` | **WARN** | `llm` | no | `traces/case_622.json` | [JUDGE_CHECK_4_UNSUPPORTED] Soft judge check 4: The plan does not propose a test to answer the user's question regarding additional spend capacity. |
| `case_624` | **PASS** | `llm` | no | `traces/case_624.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_625` | **PASS** | `llm` | no | `traces/case_625.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_626` | **PASS** | `llm` | no | `traces/case_626.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_627` | **WARN** | `llm` | no | `traces/case_627.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_628` | **PASS** | `llm` | no | `traces/case_628.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_629` | **PASS** | `llm` | no | `traces/case_629.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_631` | **PASS** | `llm` | no | `traces/case_631.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_632` | **PASS** | `llm` | no | `traces/case_632.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_634` | **PASS** | `llm` | no | `traces/case_634.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_635` | **PASS** | `llm` | no | `traces/case_635.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_638` | **WARN** | `llm` | no | `traces/case_638.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_639` | **WARN** | `llm` | no | `traces/case_639.json` | [VISUAL_CLEARANCE_UNVERIFIED_NO_LLM] 2 visual pixel/frame clearance asset(s) deferred in --no-llm mode. |
| `case_640` | **PASS** | `llm` | no | `traces/case_640.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_641` | **PASS** | `llm` | no | `traces/case_641.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_642` | **PASS** | `llm` | no | `traces/case_642.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |
| `case_643` | **PASS** | `llm` | no | `traces/case_643.json` | All deterministic evidence, reasoning, decision, and schema checks passed. |

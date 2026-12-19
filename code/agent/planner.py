"""End-to-end per-case campaign planner with LLM narrative/vision, self-check/repair, tracing, and Section 9 fallbacks."""

from __future__ import annotations

import json
import re
import traceback
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

from agent.allocator import AllocationDecision, allocate_budget
from agent.creative import (
    CreativeClearanceResult,
    VisualInspectionTask,
    build_creative_recommendations,
    evaluate_creative_clearance,
    format_ms_range,
)
from agent.data import CaseNotFoundError, DataAccessError, DataStore, MissingBriefError
from agent.experiments import (
    CompletedABAnalysis,
    PeerComparabilityResult,
    TestSlotFeasibility,
    analyze_completed_ab_tests,
    design_proposed_comparison,
    evaluate_peer_benchmarks,
    select_best_test_slot,
)
from agent.llm import (
    CreativeInspectLLMOutput,
    LLMClient,
    NarrativeLLMOutput,
    load_system_prompt,
)
from agent.metrics import to_decision_metric_item
from agent.schemas import (
    CaseBundle,
    ComparisonItem,
    CreativeRecommendationItem,
    DecisionMetricItem,
    EvidenceRefItem,
    InternalMetricStatus,
    OutputRow,
    make_fallback_row,
)
from agent.trace import CaseTrace, LLMCallRecord, TraceWriter

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _valid_source_ids(bundle: CaseBundle) -> set[str]:
    ids: set[str] = {bundle.request.case_id, bundle.brief.campaign_id}
    ids.update(bundle.scopes.keys())
    ids.update(bundle.ads.keys())
    ids.update(bundle.deliveries.keys())
    ids.update(o.report_id for o in bundle.latest_outcomes.values())
    for flist in bundle.latest_funnels.values():
        ids.update(f.report_id for f in flist)
    ids.update(s.report_id for s in bundle.latest_secondaries.values())
    ids.update(l.limit_id for l in bundle.active_ad_limits.values())
    for fl in bundle.future_ad_limits.values():
        ids.update(l.limit_id for l in fl)
    ids.update(ab.comparison_id for ab in bundle.ab_tests)
    for vlist in bundle.video_segments.values():
        ids.update(v.segment_report_id for v in vlist)
    ids.update(p.delivery_id for p in bundle.peer_benchmarks)
    ids.update(p.ad_id for p in bundle.peer_benchmarks)
    return ids


def _build_evidence_refs(
    bundle: CaseBundle,
    decision: AllocationDecision,
    ab_analyses: list[CompletedABAnalysis],
    creative_recs: list[CreativeRecommendationItem],
    clearance_audits: list[CreativeClearanceResult],
    peer_results: list[PeerComparabilityResult],
) -> list[EvidenceRefItem]:
    """Assemble 100%-verified evidence citations strictly from records present in `bundle`."""
    req = bundle.request
    refs: list[EvidenceRefItem] = [
        EvidenceRefItem(
            source_id=req.case_id,
            detail=(
                f"Budget ${req.budget_usd:g}, as_of {req.as_of}, objective {req.objective}, "
                f"limit {req.secondary_metric} {req.secondary_operator} {req.secondary_limit_pct:g}%."
            ),
        ),
        EvidenceRefItem(
            source_id=bundle.brief.campaign_id,
            detail=f"Campaign brief ({bundle.brief.brief_file}): {bundle.brief.qualifying_outcome_text}",
        ),
    ]
    seen: set[tuple[str, str]] = {(r.source_id, r.detail) for r in refs}

    def add_ref(src_id: str, detail: str) -> None:
        key = (src_id, detail)
        if src_id and key not in seen:
            seen.add(key)
            refs.append(EvidenceRefItem(source_id=src_id, detail=detail))

    # Eligible-scope candidate evidence (outcomes, secondaries, active ad_limits)
    for c in decision.candidates:
        sc = bundle.scopes[c.scope_id]
        if sc.eligible is not True and not any(c.delivery_ids[0] in a.arm_01_deliveries + a.arm_02_deliveries for a in ab_analyses):
            continue
        pm = c.metrics
        if pm.primary.source_id:
            for sid in pm.primary.source_id.split("+"):
                add_ref(
                    sid,
                    f"{c.ad_id} in {c.scope_id}: {pm.primary.reason}",
                )
        if pm.secondary.metric.source_id:
            for sid in pm.secondary.metric.source_id.split("+"):
                add_ref(
                    sid,
                    f"{c.ad_id} in {c.scope_id}: {pm.secondary.metric.reason}",
                )
        if c.active_limit is not None:
            add_ref(
                c.active_limit.limit_id,
                f"Active ad limit for {c.ad_id} in {c.scope_id}: max_spend=${c.active_limit.max_spend_usd:g} "
                f"(effective {c.active_limit.effective_on}).",
            )

    # Completed A/B tests
    for ab in ab_analyses:
        add_ref(
            ab.comparison_id,
            f"Completed A/B ({ab.arm_01_ad_id} vs {ab.arm_02_ad_id}; "
            f"{'isolated' if ab.is_isolating else 'whole-ad only'}, poolability={ab.poolability}).",
        )

    # Creative recommendations & video segments
    for cr in creative_recs:
        if cr.source_id:
            add_ref(
                cr.source_id,
                f"Supports creative recommendation on {cr.element}"
                + (f" ({cr.reference})" if cr.reference else "")
                + ".",
            )

    # Non-comparable past campaign extracts referenced by question (e.g. case_142 delivery_2039)
    for did, flist in bundle.latest_funnels.items():
        if did in req.question:
            for fsnap in flist:
                if fsnap.is_non_comparable_extract:
                    add_ref(
                        fsnap.report_id,
                        f"Reference extract {did} reports funnel event '{fsnap.event}' only (not qualifying outcome).",
                    )

    # Comparable or explicitly requested peer benchmarks
    if req.asks_peer_benchmark:
        for pr in peer_results[:4]:
            tag = "Comparable peer benchmark" if pr.is_comparable_benchmark else "Peer creative idea only (not comparable benchmark)"
            add_ref(pr.delivery_id, f"{tag} ({pr.brand} {pr.ad_id}): {'; '.join(pr.reasons)}.")

    # Sanity filter: drop any accidental ID not in valid set
    valid = _valid_source_ids(bundle)
    return [r for r in refs if r.source_id in valid]


def _build_templated_rationale(
    bundle: CaseBundle,
    decision: AllocationDecision,
    ab_analyses: list[CompletedABAnalysis],
    test_slots: list[TestSlotFeasibility],
    peer_results: list[PeerComparabilityResult],
    clearance_audits: list[CreativeClearanceResult],
) -> str:
    """Build a crisp, 100%-factual deterministic rationale (used in --no-llm or LLM fallback)."""
    req = bundle.request
    parts: list[str] = []

    # 1. Objective & allocation decision
    if decision.allocations:
        alloc_desc = ", ".join(
            f"${a.allocation_usd:g} to {a.ad_variant_id} in {a.scope.scope_id} "
            f"({bundle.scopes[a.scope.scope_id].region or bundle.scopes[a.scope.scope_id].country})"
            for a in decision.allocations
        )
        parts.append(
            f"For {req.objective} ({req.success_event}) with {req.secondary_metric} "
            f"{req.secondary_operator} {req.secondary_limit_pct:g}% as of {req.as_of}, "
            f"allocate {alloc_desc}."
        )
    else:
        parts.append(
            f"Allocate $0 of the ${req.budget_usd:g} budget as of {req.as_of} for {req.objective} "
            f"({req.secondary_metric} {req.secondary_operator} {req.secondary_limit_pct:g}%): "
            f"{' '.join(decision.unallocated_reasons)}"
        )

    # 2. Secondary compliance & funded placement summary
    cand_map = {(c.scope_id, c.ad_id): c for c in decision.candidates}
    funded_summaries = []
    for a in decision.allocations:
        c = cand_map[(a.scope.scope_id, a.ad_variant_id)]
        sec = c.metrics.secondary
        if sec.compliance_basis == "worst_case_cohort_bound":
            sec_txt = (
                f"pending audit worst-case {sec.worst_case_pct:.2f}% "
                f"(best-case {sec.best_case_pct:.2f}%, {sec.operator} {sec.limit_pct:g}%)"
            )
        else:
            sec_txt = (
                f"{sec.metric.value:.2f}% ({sec.metric.numerator}/{sec.metric.denominator}, "
                f"settled {sec.operator} {sec.limit_pct:g}%)"
            )
        p_val = c.metrics.primary.value
        p_txt = (
            f"${p_val:.2f}/outcome"
            if req.objective == "cost_per_outcome"
            else (f"${p_val:.2f} net value" if req.objective == "net_value" else f"{int(p_val or 0)} outcomes")
        )
        funded_summaries.append(f"{a.ad_variant_id}@{a.scope.scope_id} ({p_txt}; secondary {sec_txt})")
    if funded_summaries:
        parts.append("Funded placements satisfy all limits: " + "; ".join(funded_summaries) + ".")

    # 3. Excluded eligible-scope candidates (pending / breach / clearance) & what would change the plan
    pending_cands = [
        c
        for c in decision.candidates
        if bundle.scopes[c.scope_id].eligible is True
        and (
            c.metrics.secondary.metric.internal_status == InternalMetricStatus.PROVISIONAL
            or c.metrics.primary.internal_status == InternalMetricStatus.PROVISIONAL
        )
        and not c.is_eligible
    ]
    if pending_cands:
        p_notes = []
        for pc in pending_cands[:3]:
            settles = pc.metrics.secondary.metric.settles_on or pc.metrics.primary.settles_on or "after cutoff"
            if pc.metrics.secondary.worst_case_pct is not None:
                p_notes.append(
                    f"{pc.ad_id}@{pc.scope_id} (worst-case {pc.metrics.secondary.worst_case_pct:.2f}% > "
                    f"{req.secondary_limit_pct:g}%, settles {settles})"
                )
            else:
                p_notes.append(f"{pc.ad_id}@{pc.scope_id} (pending settlement {settles})")
        parts.append(
            "Deferred pending candidates not funded today: "
            + ", ".join(p_notes)
            + "; revisit only once settled reports confirm compliance."
        )

    cleared_fails = [a for a in clearance_audits if not a.is_cleared]
    if cleared_fails:
        parts.append(
            "Creative clearance excluded: "
            + "; ".join(f"{a.ad_id}@{a.scope_id} ({a.reason})" for a in cleared_fails[:2])
            + "."
        )

    # 4. Unallocated budget note
    if decision.unallocated_budget_usd > 0 and decision.allocations:
        parts.append(
            f"Leave ${decision.unallocated_budget_usd:g} unallocated after rollout caps "
            "(test costs excluded from unallocated_budget_usd)."
        )

    # 5. Completed A/B & proposed test feasibility
    if ab_analyses:
        ab = ab_analyses[0]
        parts.append(
            f"Completed test {ab.comparison_id} ({'isolated' if ab.is_isolating else 'whole-ad only'}): "
            f"{ab.finding}"
        )
    if test_slots:
        chosen = select_best_test_slot(test_slots)
        if chosen is not None:
            dl_part = (
                f", result date {chosen.result_date} vs deadline {chosen.deadline_date} "
                f"(fits_deadline={chosen.fits_deadline})"
                if chosen.deadline_date and chosen.result_date
                else ""
            )
            cap_part = (
                f", capacity {chosen.available_per_arm}/{chosen.required_per_arm} per arm "
                f"(fits_capacity={chosen.fits_capacity})"
                if chosen.required_per_arm is not None
                else ""
            )
            parts.append(
                f"Proposed test ({chosen.slot_name}): estimated cost ${chosen.estimated_cost_usd:g} vs "
                f"${chosen.available_for_test_usd:g} available after rollout "
                f"(fits_budget={chosen.fits_budget}{cap_part}{dl_part})."
            )

    # 6. Peer / past extract comparability note when requested
    if req.asks_peer_benchmark:
        non_comp_extracts = [
            did
            for did, flist in bundle.latest_funnels.items()
            if any(f.is_non_comparable_extract for f in flist) and did in req.question
        ]
        if non_comp_extracts:
            parts.append(
                f"Past extract {', '.join(non_comp_extracts)} is not a comparable performance benchmark "
                "(reports funnel clicks/sessions only, lacking qualifying outcomes and secondary rate)."
            )
        elif peer_results:
            comp_cnt = sum(1 for p in peer_results if p.is_comparable_benchmark)
            parts.append(
                f"Peer audit: {comp_cnt}/{len(peer_results)} peer deliveries are comparable performance benchmarks; "
                "non-comparable peers are used for creative ideas only."
            )

    return " ".join(parts)


def _verify_llm_narrative(
    bundle: CaseBundle,
    decision: AllocationDecision,
    narrative_out: NarrativeLLMOutput,
) -> tuple[bool, str]:
    """Verify LLM-written rationale does not hallucinate IDs or misrepresent pending metrics as measured."""
    text = narrative_out.rationale
    valid_ids = _valid_source_ids(bundle)

    # Check any explicit entity IDs mentioned in the text exist in bundle
    id_pat = re.compile(
        r"\b(?:ad_\d+|scope_\d+|delivery_\d+|outcome-report_\d+|secondary-report_\d+|ad-limit_\d+|ab-test_\d+|video-segment_\d+)\b"
    )
    for cited in id_pat.findall(text):
        if cited not in valid_ids:
            return False, f"LLM cited non-existent ID '{cited}'"

    # Guard against claiming a pending/provisional candidate is confirmed/compliant
    pending_ads = {
        c.ad_id
        for c in decision.candidates
        if c.metrics.secondary.metric.internal_status == InternalMetricStatus.PROVISIONAL
        and not c.metrics.secondary.establishes_compliance
    }
    funded_ads = {a.ad_variant_id for a in decision.allocations}
    for pad in pending_ads - funded_ads:
        if re.search(rf"\b{re.escape(pad)}\b[^.]*\b(?:confirmed|measured|meets the limit|clears the limit)\b", text, re.I):
            return False, f"LLM described pending ad '{pad}' as confirmed/compliant"

    return True, "ok"


def self_check_row(
    bundle: CaseBundle,
    decision: AllocationDecision,
    row: OutputRow,
) -> list[str]:
    """Run deterministic Hard Rule checks on a candidate OutputRow before writing."""
    errors: list[str] = []
    req = bundle.request
    budget = round(float(req.budget_usd), 2)
    alloc_sum = round(sum(a.allocation_usd for a in row.allocations), 2)
    unalloc = row.unallocated_budget_usd

    if unalloc is None:
        errors.append("unallocated_budget_usd is None on non-fallback row")
    elif abs((alloc_sum + unalloc) - budget) > 1e-4:
        errors.append(f"budget mismatch: {alloc_sum} + {unalloc} != {budget}")

    cand_map = {(c.scope_id, c.ad_id): c for c in decision.candidates}
    scope_totals: dict[str, float] = {}
    for a in row.allocations:
        key = (a.scope.scope_id, a.ad_variant_id)
        if key not in cand_map:
            errors.append(f"funded unknown placement {key}")
            continue
        c = cand_map[key]
        if not c.is_eligible:
            errors.append(f"funded ineligible placement {key}: {c.exclusion_reasons}")
        if not c.metrics.secondary.establishes_compliance:
            errors.append(f"funded placement {key} without established secondary compliance")
        if a.allocation_usd > c.effective_headroom_usd + 1e-4:
            errors.append(f"allocation {a.allocation_usd} exceeds headroom {c.effective_headroom_usd} on {key}")
        scope_totals[a.scope.scope_id] = scope_totals.get(a.scope.scope_id, 0.0) + a.allocation_usd

    for sid, stot in scope_totals.items():
        sc = bundle.scopes[sid]
        if sc.max_spend_usd is not None and stot > sc.max_spend_usd + 1e-4:
            errors.append(f"scope cap breached on {sid}: {stot} > {sc.max_spend_usd}")

    for sh in req.active_shared_caps:
        ad_set = set(sh["ad_ids"])
        sh_tot = sum(a.allocation_usd for a in row.allocations if a.ad_variant_id in ad_set)
        if sh_tot > float(sh["cap_usd"]) + 1e-4:
            errors.append(f"shared cap breached on {ad_set}: {sh_tot} > {sh['cap_usd']}")

    valid_ids = _valid_source_ids(bundle)
    for ref in row.evidence_refs:
        if ref.source_id not in valid_ids:
            errors.append(f"evidence_ref source_id not in case bundle: {ref.source_id}")

    # Verify JSON round-trip validity
    try:
        csv_d = row.to_csv_dict()
        for col in [
            "allocations_json",
            "decision_metrics_json",
            "creative_recommendations_json",
            "comparisons_json",
            "evidence_refs_json",
        ]:
            parsed = json.loads(csv_d[col])
            if not isinstance(parsed, list):
                errors.append(f"{col} is not a JSON array")
    except Exception as exc:
        errors.append(f"JSON serialization failed: {exc}")

    return errors


def _run_visual_inspections(
    bundle: CaseBundle,
    tasks: list[VisualInspectionTask],
    llm: LLMClient,
    dataset_dir: Path,
) -> tuple[dict[tuple[str, str], tuple[bool, str, Optional[str]]], list[LLMCallRecord]]:
    """Run optional cached multimodal LLM inspection on `VisualInspectionTask` items (images only unless frames exist)."""
    results: dict[tuple[str, str], tuple[bool, str, Optional[str]]] = {}
    all_calls: list[LLMCallRecord] = []
    if not llm.enabled or not tasks:
        return results, all_calls

    sys_prompt = load_system_prompt(PROMPTS_DIR / "creative_inspect.md")
    for t in tasks:
        allowed_exts = (".jpg", ".jpeg", ".png", ".mp4") if llm.provider == "gemini" else (".jpg", ".jpeg", ".png")
        media_files = [dataset_dir / p for p in t.media_paths if p.lower().endswith(allowed_exts) and (dataset_dir / p).is_file()]
        if not media_files:
            # No inspectable media asset available; skip cleanly without fabricating details
            continue
        asset_cache_scope = f"vis_{t.ad_id}_{t.window_start_ms}_{t.window_end_ms}"
        window_note = (
            f"played_window_seconds={t.window_start_ms / 1000.0:.1f}s-{t.window_end_ms / 1000.0:.1f}s from start of original video"
            if (t.window_start_ms is not None and t.window_end_ms is not None)
            else "full_asset"
        )
        payload = {
            "goal": bundle.brief.about,
            "primary_metric": bundle.request.objective,
            "secondary_limit": f"{bundle.request.secondary_metric} {bundle.request.secondary_operator} {bundle.request.secondary_limit_pct}%",
            "ad_id": t.ad_id,
            "copy_text": t.ad_copy or "",
            "media_or_frames_with_seconds": [f"{p.name} ({window_note})" for p in media_files],
            "segment_engagement_counts": [],
            "computed_metrics_with_statuses": {},
            "isolating_ab": None,
            "clearance_rule": t.clearance_rule,
        }
        parsed, calls = llm.call_json(
            case_id=bundle.request.case_id,
            cache_scope_id=asset_cache_scope,
            purpose="creative_inspect",
            model=llm.vision_model,
            system_prompt=sys_prompt,
            user_payload=payload,
            response_model=CreativeInspectLLMOutput,
            image_paths=media_files[:3],
        )
        all_calls.extend(calls)
        if parsed and parsed.clearance_check and parsed.clearance_check.evaluated and parsed.clearance_check.passed is not None:
            loc = parsed.observations[0].locator if parsed.observations else None
            results[(t.scope_id, t.ad_id)] = (
                bool(parsed.clearance_check.passed),
                parsed.clearance_check.reason or "Visual clearance evaluated.",
                loc,
            )
    return results, all_calls


def plan_case(
    case_id: str,
    store: DataStore,
    llm: Optional[LLMClient] = None,
    tracer: Optional[TraceWriter] = None,
    dataset_dir: Optional[Path] = None,
    known_budget_override: Optional[float] = None,
) -> tuple[OutputRow, CaseTrace]:
    """Generate a validated OutputRow and CaseTrace for one case_id.

    Section 9 guarantee: catches every error per case, writes trace with traceback,
    and returns a schema-valid conservative fallback row on unrecoverable errors.
    """
    llm_client = llm if llm is not None else LLMClient(enabled=False)
    ds_dir = dataset_dir or (Path(__file__).resolve().parents[2] / "dataset")
    llm_calls: list[LLMCallRecord] = []

    def _emit_fallback(category: str, detail: str, needed: str, budget_val: Optional[float], tb: Optional[str]) -> tuple[OutputRow, CaseTrace]:
        fb_row = make_fallback_row(
            case_id=case_id,
            known_budget_usd=budget_val,
            failure_category=category,
            detail=detail,
            needed_for_plan=needed,
        )
        tr = CaseTrace(
            case_id=case_id,
            timestamp=TraceWriter.now_iso(),
            budget_usd=budget_val,
            unallocated_budget_usd=budget_val,
            narrative_source="fallback",
            llm_calls=llm_calls,
            self_check_passed=False,
            self_check_errors=[f"{category}: {detail}"],
            is_fallback=True,
            failure_category=category,
            error_traceback=tb,
            final_output_row=fb_row.to_csv_dict(),
        )
        if tracer is not None:
            tracer.write_trace(tr)
            for c in llm_calls:
                tracer.record_usage(c)
        return fb_row, tr

    # Step 1: Load cutoff-enforced CaseBundle
    try:
        bundle = store.get_case_bundle(case_id)
    except MissingBriefError as exc:
        bval = known_budget_override if known_budget_override is not None else store.get_request_budget(case_id)
        return _emit_fallback(
            "missing_brief",
            str(exc),
            "Provide the campaign brief markdown file matching campaign_id.",
            bval,
            traceback.format_exc(),
        )
    except CaseNotFoundError as exc:
        return _emit_fallback(
            "case_not_found",
            str(exc),
            "Verify case_id exists in marketing_requests.csv and cleaned.sqlite.",
            known_budget_override,
            traceback.format_exc(),
        )
    except DataAccessError as exc:
        return _emit_fallback(
            "database_access_failure",
            str(exc),
            "Restore read access to cleaned.sqlite and dataset/*.sqlite.",
            known_budget_override,
            traceback.format_exc(),
        )
    except Exception as exc:
        bval = known_budget_override if known_budget_override is not None else store.get_request_budget(case_id)
        return _emit_fallback(
            "unexpected_exception",
            f"{type(exc).__name__}: {exc}",
            "Inspect trace traceback and resolve data/runtime error.",
            bval,
            traceback.format_exc(),
        )

    try:
        # Step 2: Creative clearance (+ optional multimodal inspection)
        overrides, clearance_audits, visual_tasks = evaluate_creative_clearance(bundle)
        if llm_client.enabled and visual_tasks:
            vis_res, vis_calls = _run_visual_inspections(bundle, visual_tasks, llm_client, ds_dir)
            llm_calls.extend(vis_calls)
            if vis_res:
                overrides, clearance_audits, visual_tasks = evaluate_creative_clearance(
                    bundle, visual_results=vis_res
                )

        # Step 3: Deterministic budget allocation
        decision = allocate_budget(bundle, creative_eligibility=overrides)

        # Step 4: Completed A/B analyses, peer comparability, creative recs, proposed test
        ab_analyses = analyze_completed_ab_tests(bundle)
        peer_results = evaluate_peer_benchmarks(bundle)
        funded_ads = [a.ad_variant_id for a in decision.allocations]
        creative_recs = build_creative_recommendations(bundle, funded_ads, bundle.ab_tests, clearance_audits)
        proposed_comp, test_slots = design_proposed_comparison(bundle, decision, ab_analyses, creative_recs)

        comparisons: list[ComparisonItem] = [a.comparison_item for a in ab_analyses]
        if proposed_comp is not None:
            comparisons.append(proposed_comp)

        # Decision metrics for all eligible-scope placements (and any A/B-referenced placements)
        ab_deliv_set = {did for a in ab_analyses for did in (a.arm_01_deliveries + a.arm_02_deliveries)}
        decision_metrics: list[DecisionMetricItem] = [
            to_decision_metric_item(c.metrics)
            for c in decision.candidates
            if bundle.scopes[c.scope_id].eligible is True or any(d in ab_deliv_set for d in c.delivery_ids)
        ]

        # Verified evidence citations
        evidence_refs = _build_evidence_refs(
            bundle, decision, ab_analyses, creative_recs, clearance_audits, peer_results
        )

        # Step 5: Deterministic templated narrative + optional LLM narrative refinement
        templated_rationale = _build_templated_rationale(
            bundle, decision, ab_analyses, test_slots, peer_results, clearance_audits
        )
        rationale = templated_rationale
        narrative_source = "templated"

        if llm_client.enabled:
            nar_sys = load_system_prompt(PROMPTS_DIR / "narrative.md")
            facts_payload = {
                "brief_facts": {
                    "case_id": bundle.request.case_id,
                    "campaign": bundle.brief.title,
                    "as_of": bundle.request.as_of,
                    "decision_deadline": bundle.request.decision_deadline,
                    "budget_usd": bundle.request.budget_usd,
                    "objective": bundle.request.objective,
                    "success_event": bundle.request.success_event,
                    "secondary_limit": f"{bundle.request.secondary_metric} {bundle.request.secondary_operator} {bundle.request.secondary_limit_pct}%",
                    "question": bundle.request.question,
                },
                "allocations": [a.model_dump(mode="json") for a in decision.allocations],
                "unallocated_budget_usd": decision.unallocated_budget_usd,
                "unallocated_reasons": decision.unallocated_reasons,
                "metrics_with_statuses": [dm.model_dump(mode="json") for dm in decision_metrics],
                "completed_test_summaries": [a.finding for a in ab_analyses],
                "computed_test_feasibility": [asdict(s) for s in test_slots],
                "peer_comparability_notes": [
                    f"{p.brand} ({p.delivery_id}): comparable={p.is_comparable_benchmark} ({'; '.join(p.reasons)})"
                    for p in peer_results[:4]
                ],
                "creative_clearance_notes": [
                    f"{a.ad_id}@{a.scope_id}: {a.basis} ({a.reason})"
                    for a in clearance_audits
                    if a.basis != "no_gate"
                ],
                "evidence_ids": [e.source_id for e in evidence_refs],
            }
            nar_out, nar_calls = llm_client.call_json(
                case_id=case_id,
                cache_scope_id=f"nar_{case_id}",
                purpose="narrative",
                model=llm_client.narrative_model,
                system_prompt=nar_sys,
                user_payload=facts_payload,
                response_model=NarrativeLLMOutput,
            )
            llm_calls.extend(nar_calls)
            if nar_out is not None:
                ok, _ = _verify_llm_narrative(bundle, decision, nar_out)
                if ok:
                    rationale = nar_out.rationale
                    narrative_source = "llm"

        row = OutputRow(
            case_id=case_id,
            allocations=decision.allocations,
            unallocated_budget_usd=decision.unallocated_budget_usd,
            decision_metrics=decision_metrics,
            creative_recommendations=creative_recs,
            comparisons=comparisons,
            evidence_refs=evidence_refs,
            rationale=rationale,
        )

        # Step 6: Deterministic self-check & repair loop
        check_errors = self_check_row(bundle, decision, row)
        repair_attempts = 0
        if check_errors:
            repair_attempts = 1
            decision = allocate_budget(bundle, creative_eligibility=overrides)
            row = OutputRow(
                case_id=case_id,
                allocations=decision.allocations,
                unallocated_budget_usd=decision.unallocated_budget_usd,
                decision_metrics=decision_metrics,
                creative_recommendations=creative_recs,
                comparisons=comparisons,
                evidence_refs=evidence_refs,
                rationale=templated_rationale,
            )
            narrative_source = "templated"
            check_errors = self_check_row(bundle, decision, row)

        if check_errors:
            return _emit_fallback(
                "invalid_allocation",
                "; ".join(check_errors),
                "Resolve deterministic constraint failure before allocating budget.",
                bundle.request.budget_usd,
                None,
            )

        trace = CaseTrace(
            case_id=case_id,
            timestamp=TraceWriter.now_iso(),
            campaign_id=bundle.request.campaign_id,
            as_of=bundle.request.as_of,
            decision_deadline=bundle.request.decision_deadline,
            budget_usd=bundle.request.budget_usd,
            objective=bundle.request.objective,
            secondary_rule=f"{bundle.request.secondary_metric} {bundle.request.secondary_operator} {bundle.request.secondary_limit_pct}%",
            cutoff_excluded_counts=bundle.cutoff_excluded_counts,
            retrieved_ids={
                "brief": [bundle.brief.brief_file],
                "scopes": sorted(bundle.scopes.keys()),
                "deliveries": sorted(bundle.deliveries.keys()),
                "outcomes": sorted(o.report_id for o in bundle.latest_outcomes.values()),
                "secondaries": sorted(s.report_id for s in bundle.latest_secondaries.values()),
                "ad_limits": sorted(l.limit_id for l in bundle.active_ad_limits.values()),
                "ab_tests": sorted(a.comparison_id for a in bundle.ab_tests),
                "video_segments": sorted(v.segment_report_id for vs in bundle.video_segments.values() for v in vs),
                "peers": sorted(p.delivery_id for p in bundle.peer_benchmarks),
            },
            creative_clearance_audits=[asdict(a) for a in clearance_audits],
            visual_inspection_tasks=[asdict(t) for t in visual_tasks],
            candidate_evaluations=[
                {
                    "scope_id": c.scope_id,
                    "ad_id": c.ad_id,
                    "delivery_ids": c.delivery_ids,
                    "is_eligible": c.is_eligible,
                    "exclusion_reasons": c.exclusion_reasons,
                    "effective_headroom_usd": c.effective_headroom_usd,
                    "primary_internal_status": c.metrics.primary.internal_status.value,
                    "primary_output_status": c.metrics.primary.output_status.value,
                    "primary_value": c.metrics.primary.value,
                    "secondary_internal_status": c.metrics.secondary.metric.internal_status.value,
                    "secondary_output_status": c.metrics.secondary.metric.output_status.value,
                    "secondary_value": c.metrics.secondary.metric.value,
                    "establishes_compliance": c.metrics.secondary.establishes_compliance,
                }
                for c in decision.candidates
            ],
            allocation_mode=decision.mode,
            allocations=[a.model_dump(mode="json") for a in decision.allocations],
            unallocated_budget_usd=decision.unallocated_budget_usd,
            unallocated_reasons=decision.unallocated_reasons,
            completed_ab_analyses=[
                {
                    "comparison_id": a.comparison_id,
                    "is_isolating": a.is_isolating,
                    "poolability": a.poolability,
                    "finding": a.finding,
                }
                for a in ab_analyses
            ],
            peer_comparability=[asdict(p) for p in peer_results],
            test_feasibility_slots=[asdict(s) for s in test_slots],
            narrative_source=narrative_source,
            llm_calls=llm_calls,
            self_check_passed=True,
            self_check_errors=[],
            repair_attempts=repair_attempts,
            is_fallback=False,
            final_output_row=row.to_csv_dict(),
        )
        if tracer is not None:
            tracer.write_trace(trace)
            for c in llm_calls:
                tracer.record_usage(c)
        return row, trace

    except Exception as exc:
        return _emit_fallback(
            "unexpected_exception",
            f"{type(exc).__name__}: {exc}",
            "Inspect trace traceback and resolve unexpected error.",
            bundle.request.budget_usd,
            traceback.format_exc(),
        )

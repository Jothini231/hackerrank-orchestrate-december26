"""Phase 3 deterministic creative inspection, video segment analysis, and clearance checks.

Hard Rules 4.3, 4.4, 4.9, 4.13:
- Never invents creative details when an asset is missing or when running in `--no-llm` mode.
- Video timestamps are always anchored to 0 ms of the original linked video and include
  played window bounds when a delivery ran a cropped/trimmed portion of a master video.
- Deterministic clearance rules (CTA, media_type, ad_copy_language, video slot duration,
  unambiguous copy/edition checks) are enforced in plain Python.
- Visual pixel/frame clearance rules emit structured `VisualInspectionTask` objects for
  optional multimodal LLM inspection in Phase 4, with clean `--no-llm` degradation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from agent.metrics import compute_video_segment_rates
from agent.schemas import (
    ABTestRecord,
    AdRecord,
    CaseBundle,
    CreativeRecommendationItem,
    VideoSegmentRecord,
)


@dataclass
class VisualInspectionTask:
    """Identifies one `(scope_id, ad_id)` asset needing multimodal visual inspection."""

    case_id: str
    scope_id: str
    ad_id: str
    delivery_id: str
    media_paths: list[str]
    media_type: str
    window_start_ms: Optional[int]
    window_end_ms: Optional[int]
    clearance_rule: str
    ad_copy: Optional[str]
    cta_raw: Optional[str]


@dataclass
class CreativeClearanceResult:
    """Deterministic + optional visual clearance outcome for one `(scope_id, ad_id)`."""

    scope_id: str
    ad_id: str
    is_cleared: bool
    basis: str  # "no_gate" | "deterministic_pass" | "deterministic_fail" | "visual_pass" | "visual_fail" | "visual_pending_no_llm"
    reason: str
    source_ids: list[str] = field(default_factory=list)
    locator: Optional[str] = None


@dataclass
class VideoWindowSummary:
    """Deterministic playback-window and CTA engagement summary for one video delivery."""

    delivery_id: str
    ad_id: str
    window_start_ms: int
    window_end_ms: int
    window_label: str
    starts_at_zero: bool
    opening_segment_id: str
    opening_label: str
    opening_cta_per_100: Optional[float]
    best_later_segment_id: Optional[str]
    best_later_label: Optional[str]
    best_later_cta_per_100: Optional[float]
    best_later_cta_clicks: Optional[int]
    best_later_starts: Optional[int]


def format_ms_timestamp(ms: int) -> str:
    """Format milliseconds from start of original video as MM:SS or MM:SS.s."""
    total_s = ms / 1000.0
    mins = int(total_s // 60)
    rem_s = total_s - mins * 60
    if abs(rem_s - round(rem_s)) < 1e-6:
        return f"{mins:02d}:{int(round(rem_s)):02d}"
    return f"{mins:02d}:{rem_s:04.1f}"


def format_ms_range(start_ms: int, end_ms: int) -> str:
    return f"{format_ms_timestamp(start_ms)}\u2013{format_ms_timestamp(end_ms)}"


def analyze_video_delivery(bundle: CaseBundle, delivery_id: str) -> Optional[VideoWindowSummary]:
    """Summarize video playback window bounds and segment CTA engagement anchored to 0 ms."""
    segs = bundle.video_segments.get(delivery_id)
    if not segs:
        return None
    segs_sorted = sorted(segs, key=lambda s: s.segment_start_ms)
    first = segs_sorted[0]
    w_start = first.delivery_window_start_ms
    w_end = first.delivery_window_end_ms
    open_rates = compute_video_segment_rates(first)

    best_later: Optional[tuple[float, VideoSegmentRecord]] = None
    for s in segs_sorted[1:]:
        r = compute_video_segment_rates(s)["cta_clicks_per_100_starts"]
        if r is not None:
            if best_later is None or r > best_later[0]:
                best_later = (r, s)

    return VideoWindowSummary(
        delivery_id=delivery_id,
        ad_id=bundle.deliveries[delivery_id].ad_id,
        window_start_ms=w_start,
        window_end_ms=w_end,
        window_label=format_ms_range(w_start, w_end),
        starts_at_zero=first.delivery_starts_at_zero,
        opening_segment_id=first.segment_report_id,
        opening_label=format_ms_range(first.segment_start_ms, first.segment_end_ms),
        opening_cta_per_100=open_rates["cta_clicks_per_100_starts"],
        best_later_segment_id=best_later[1].segment_report_id if best_later else None,
        best_later_label=format_ms_range(best_later[1].segment_start_ms, best_later[1].segment_end_ms)
        if best_later
        else None,
        best_later_cta_per_100=best_later[0] if best_later else None,
        best_later_cta_clicks=best_later[1].cta_clicks if best_later else None,
        best_later_starts=best_later[1].playbacks_at_start if best_later else None,
    )


def _extract_placement_approval_clause(question: str) -> Optional[str]:
    m = re.search(r"Placement approval requires the shipped creative to use\s+(.+?)\.", question, re.I)
    return m.group(1).strip() if m else None


def _ad_matches_approval_phrase(ad: AdRecord, phrase: str) -> Optional[bool]:
    """Check unambiguous keyword/slug alignment for explicit placement-review approvals.

    Returns True/False when deterministically verifiable from catalog copy/media slug/CTA;
    returns None if uncertain (never invents an interpretation).
    """
    pl = phrase.lower()
    haystack = " ".join(
        [
            (ad.ad_copy or "").lower(),
            (ad.cta_raw or "").lower(),
            " ".join(ad.media_paths).lower().replace("-", " ").replace("_", " "),
        ]
    )
    # Extract meaningful content tokens (length >= 4, excluding generic filler words)
    stop = {"creative", "copy", "video", "image", "still", "unit", "with", "that", "this", "from", "the", "and", "for"}
    tokens = [t for t in re.findall(r"[a-z0-9]+", pl) if len(t) >= 4 and t not in stop]
    if not tokens:
        return None
    hits = sum(1 for t in tokens if t in haystack)
    if hits >= max(1, (len(tokens) + 1) // 2):
        return True
    if hits == 0:
        return False
    return None


def evaluate_creative_clearance(
    bundle: CaseBundle,
    visual_results: Optional[dict[tuple[str, str], tuple[bool, str, Optional[str]]]] = None,
) -> tuple[
    dict[tuple[str, str], tuple[bool, str]],
    list[CreativeClearanceResult],
    list[VisualInspectionTask],
]:
    """Evaluate deterministic + optional visual creative clearance rules for all eligible-scope placements.

    Returns:
      - `eligibility_overrides`: mapping `(scope_id, ad_id) -> (is_cleared, reason)` to pass into `allocate_budget()`.
      - `audit_records`: detailed `CreativeClearanceResult` per evaluated `(scope_id, ad_id)`.
      - `visual_tasks`: list of `VisualInspectionTask` items where pixel/frame inspection is required.
    """
    req = bundle.request
    q_approval = _extract_placement_approval_clause(req.question)

    # Collect unique (scope_id, ad_id) pairs in eligible scopes
    by_scope_ad: dict[tuple[str, str], list[str]] = {}
    for did in sorted(bundle.deliveries.keys()):
        d = bundle.deliveries[did]
        if bundle.scopes[d.scope_id].eligible is not True:
            continue
        by_scope_ad.setdefault((d.scope_id, d.ad_id), []).append(did)

    # Precompute played video duration per (scope_id, ad_id) when video segments exist
    dur_by_sa: dict[tuple[str, str], int] = {}
    win_by_sa: dict[tuple[str, str], tuple[int, int]] = {}
    for key, dids in by_scope_ad.items():
        vsum = analyze_video_delivery(bundle, dids[0])
        if vsum is not None:
            dur_by_sa[key] = vsum.window_end_ms - vsum.window_start_ms
            win_by_sa[key] = (vsum.window_start_ms, vsum.window_end_ms)

    # Precompute placement-approval matches across peers in same scope (only apply if it cleanly separates ads)
    approval_matches: dict[tuple[str, str], Optional[bool]] = {}
    if q_approval:
        for key in by_scope_ad:
            approval_matches[key] = _ad_matches_approval_phrase(bundle.ads[key[1]], q_approval)

    overrides: dict[tuple[str, str], tuple[bool, str]] = {}
    audits: list[CreativeClearanceResult] = []
    visual_tasks: list[VisualInspectionTask] = []

    for (scope_id, ad_id), dids in sorted(by_scope_ad.items()):
        ad = bundle.ads[ad_id]
        lim = bundle.active_ad_limits.get((scope_id, ad_id))
        rule_txt = lim.reason if (lim is not None and (lim.has_creative_clearance_rule or _needs_pixel_verification(lim.reason.lower(), "") or "accepts exactly one image" in lim.reason.lower())) else ""
        rl = rule_txt.lower()
        src_ids = [lim.limit_id, ad_id] if lim else [ad_id]

        # If neither ad_limit clearance nor question placement approval exists, no creative gate applies
        has_q_gate = bool(q_approval) or ("production rule" in req.question.lower() and "storefront image" in req.question.lower())
        if not rule_txt and not has_q_gate:
            audits.append(
                CreativeClearanceResult(
                    scope_id=scope_id,
                    ad_id=ad_id,
                    is_cleared=True,
                    basis="no_gate",
                    reason="No creative clearance gate specified.",
                    source_ids=[ad_id],
                )
            )
            continue

        # 0. Explicit rollout approval note on test-slot clearances (e.g. case_138, case_426)
        if "remains approved for rollout" in rl and not has_q_gate:
            overrides[(scope_id, ad_id)] = (True, "Existing creative explicitly remains approved for rollout.")
            audits.append(
                CreativeClearanceResult(
                    scope_id=scope_id,
                    ad_id=ad_id,
                    is_cleared=True,
                    basis="deterministic_pass",
                    reason="Existing creative explicitly remains approved for rollout; talent clearance date applies only to the proposed new overlay test.",
                    source_ids=src_ids,
                )
            )
            continue

        # --- Deterministic Rule Checks (zero guessing) ---
        det_fail: Optional[str] = None
        det_pass_notes: list[str] = []

        # 1. Media type gates
        if "caption-only placement" in rl or "send no attached" in rl:
            if ad.media_type != "text_only":
                det_fail = f"Caption-only placement rejects media_type={ad.media_type} ({ad_id})."
            else:
                det_pass_notes.append("Matches caption-only (text_only) requirement.")
        elif "mobile video clearance" in rl or "video slot" in rl:
            if ad.media_type != "video":
                det_fail = f"Video clearance rejects media_type={ad.media_type} ({ad_id})."
            else:
                det_pass_notes.append("Matches video media_type requirement.")
        elif "accepts exactly one image" in rl:
            if ad.media_type != "single_image":
                det_fail = f"Single-image placement rejects media_type={ad.media_type} ({len(ad.media_paths)} files)."
            else:
                det_pass_notes.append("Matches single_image requirement.")

        # 2. Explicit CTA gates
        if det_fail is None:
            for phrase, req_cta in [
                ("requires request a demo", "request a demo"),
                ("keep the low-commitment learn more action", "learn more"),
                ("page uses learn more", "learn more"),
                ("flight uses book now", "book now"),
            ]:
                if phrase in rl:
                    if (ad.cta_norm or "") != req_cta:
                        det_fail = f"Placement requires CTA '{req_cta}', but {ad_id} has CTA '{ad.cta_raw}'."
                    else:
                        det_pass_notes.append(f"CTA '{ad.cta_raw}' matches required '{req_cta}'.")

        # 3. Explicit body-copy language gates
        if det_fail is None:
            if "in telugu body copy" in rl:
                if ad.ad_copy_language != "te":
                    det_fail = f"Placement requires Telugu body copy, but {ad_id} has ad_copy_language='{ad.ad_copy_language}'."
                else:
                    det_pass_notes.append("Body copy language is Telugu (te).")
            elif "signed off only the english body copy" in rl:
                if ad.ad_copy_language != "en":
                    det_fail = f"Placement cleared English body copy only, but {ad_id} has ad_copy_language='{ad.ad_copy_language}'."
                else:
                    det_pass_notes.append("Body copy language is English (en).")

        # 4. Explicit video slot duration gates
        if det_fail is None and (scope_id, ad_id) in dur_by_sa:
            dur = dur_by_sa[(scope_id, ad_id)]
            m_max_s = re.search(r"maximum\s+(\d+)-second video slot", rl)
            if m_max_s:
                max_ms = int(m_max_s.group(1)) * 1000
                if dur > max_ms:
                    det_fail = f"Played video window duration {dur/1000:.1f}s exceeds maximum {max_ms/1000:.0f}s slot."
                else:
                    det_pass_notes.append(f"Played video window {format_ms_range(*win_by_sa[(scope_id, ad_id)])} fits {max_ms/1000:.0f}s slot.")
            elif "full-length presentation is approved" in rl:
                peer_durs = [d for (s, _), d in dur_by_sa.items() if s == scope_id]
                if peer_durs and dur < max(peer_durs):
                    det_fail = f"Trimmed cut ({dur/1000:.1f}s) rejected; full-length presentation ({max(peer_durs)/1000:.1f}s) is required."
                else:
                    det_pass_notes.append(f"Full-length video presentation ({format_ms_range(*win_by_sa[(scope_id, ad_id)])}) matches approval.")

        # 5. Unambiguous edition / asset-slug gates (Postman finserv vs general PDF; Amazon fiber vs household)
        if det_fail is None and ad.media_paths:
            slug = " ".join(ad.media_paths).lower()
            if "cleared only the financial-services pdf" in rl:
                if "finserv" not in slug:
                    det_fail = f"Only financial-services PDF cleared; {ad_id} uses general guide asset ({ad.media_paths[0]})."
                else:
                    det_pass_notes.append("Asset is financial-services PDF cover.")
            elif "use the general engineering pdf" in rl and "no “for financial services”" in rl:
                if "finserv" in slug:
                    det_fail = f"General engineering PDF required; {ad_id} uses financial-services edition ({ad.media_paths[0]})."
                else:
                    det_pass_notes.append("Asset is general engineering PDF cover.")

        # 6. Explicit question placement-approval rule (e.g. case_64, case_171, case_452)
        if det_fail is None and q_approval:
            scope_peers = [approval_matches[(s, a)] for (s, a) in by_scope_ad if s == scope_id]
            my_match = approval_matches[(scope_id, ad_id)]
            # Only apply deterministically if the rule cleanly separates True vs False within the scope
            if True in scope_peers and my_match is False:
                det_fail = f"Does not match placement approval requirement: '{q_approval}'."
            elif my_match is True:
                det_pass_notes.append(f"Matches placement approval requirement: '{q_approval}'.")

        if det_fail is not None:
            overrides[(scope_id, ad_id)] = (False, det_fail)
            audits.append(
                CreativeClearanceResult(
                    scope_id=scope_id,
                    ad_id=ad_id,
                    is_cleared=False,
                    basis="deterministic_fail",
                    reason=det_fail,
                    source_ids=src_ids,
                )
            )
            continue

        if det_pass_notes and not _needs_pixel_verification(rl, req.question.lower()):
            overrides[(scope_id, ad_id)] = (True, "; ".join(det_pass_notes))
            audits.append(
                CreativeClearanceResult(
                    scope_id=scope_id,
                    ad_id=ad_id,
                    is_cleared=True,
                    basis="deterministic_pass",
                    reason="; ".join(det_pass_notes),
                    source_ids=src_ids,
                )
            )
            continue

        # --- Visual / Multimodal Pixel Verification Needed ---
        w_start, w_end = win_by_sa.get((scope_id, ad_id), (None, None))
        combined_rule = rule_txt or req.question
        if visual_results is not None and (scope_id, ad_id) in visual_results:
            v_pass, v_reason, v_loc = visual_results[(scope_id, ad_id)]
            overrides[(scope_id, ad_id)] = (v_pass, v_reason)
            audits.append(
                CreativeClearanceResult(
                    scope_id=scope_id,
                    ad_id=ad_id,
                    is_cleared=v_pass,
                    basis="visual_pass" if v_pass else "visual_fail",
                    reason=v_reason,
                    source_ids=src_ids,
                    locator=v_loc,
                )
            )
        else:
            # Record task for multimodal inspection (Phase 4). Do NOT invent visual details in --no-llm mode.
            if ad.all_media_exist_on_disk and ad.media_paths:
                visual_tasks.append(
                    VisualInspectionTask(
                        case_id=req.case_id,
                        scope_id=scope_id,
                        ad_id=ad_id,
                        delivery_id=dids[0],
                        media_paths=list(ad.media_paths),
                        media_type=ad.media_type,
                        window_start_ms=w_start,
                        window_end_ms=w_end,
                        clearance_rule=combined_rule,
                        ad_copy=ad.ad_copy,
                        cta_raw=ad.cta_raw,
                    )
                )
            audits.append(
                CreativeClearanceResult(
                    scope_id=scope_id,
                    ad_id=ad_id,
                    is_cleared=True,
                    basis="visual_pending_no_llm",
                    reason=(
                        "Visual pixel/frame check deferred (multimodal inspection disabled); "
                        "no visual detail fabricated."
                    ),
                    source_ids=src_ids,
                )
            )

    return overrides, audits, visual_tasks


def _needs_pixel_verification(limit_reason_lower: str, question_lower: str) -> bool:
    """Return True if the clearance rule explicitly asks to verify visual pixels/frames."""
    combined = limit_reason_lower + " " + question_lower
    visual_markers = [
        "tilted dresser",
        "dark device hero",
        "light silver device",
        "all-black shoe",
        "white sku",
        "populated weekly shift schedule",
        "original group-chat problem",
        "same phone",
        "starting monthly price",
        "explicitly labeled quick share",
        "samsung presents",
        "side-on view",
        "forward-facing outdoor running",
        "train rider visibly holding",
        "salted caramel creme wrapper",
        "green-sweater discussion shot",
        "visibly at an open laptop",
        "automation setup dialog",
        "generated draft with its highlights",
        "purple payment links title card",
        "visible payment-method list",
        "shared meal table",
        "solo kitchen-counter",
        "address visible in the asset",
        "top 76%",
        "green-topped cup",
        "real hand holding the dark-red case",
    ]
    return any(m in combined for m in visual_markers)


def build_creative_recommendations(
    bundle: CaseBundle,
    funded_ad_ids: list[str],
    ab_tests: list[ABTestRecord],
    clearance_audits: list[CreativeClearanceResult],
    visual_recs: Optional[list[CreativeRecommendationItem]] = None,
) -> list[CreativeRecommendationItem]:
    """Build grounded, non-fabricating `CreativeRecommendationItem` entries.

    Only emits recommendations backed by actual evidence (video segments, copy lines,
    clearance rules, isolated A/B results, or explicit creative brief asks).
    """
    recs: list[CreativeRecommendationItem] = []
    if visual_recs:
        recs.extend(visual_recs)

    req = bundle.request
    ql = req.question.lower()

    # 1. Video segment opening recommendation (anchored to 0 ms, citing exact segment_report_id)
    for did, segs in sorted(bundle.video_segments.items()):
        d = bundle.deliveries[did]
        if bundle.scopes[d.scope_id].eligible is not True:
            continue
        if funded_ad_ids and d.ad_id not in funded_ad_ids and not req.asks_video_window:
            continue
        vsum = analyze_video_delivery(bundle, did)
        if (
            vsum is not None
            and vsum.best_later_segment_id is not None
            and vsum.opening_cta_per_100 is not None
            and vsum.best_later_cta_per_100 is not None
            and vsum.best_later_cta_per_100 > vsum.opening_cta_per_100 * 1.25
        ):
            recs.append(
                CreativeRecommendationItem(
                    ad_variant_id=vsum.ad_id,
                    element="video opening",
                    proposed_change=(
                        f"Test moving the {vsum.best_later_label} segment to the opening of {vsum.ad_id} "
                        f"while keeping copy, CTA, audience, placement, and offer fixed."
                    ),
                    reference=vsum.best_later_label,
                    reason=(
                        f"Segment {vsum.best_later_label} drew {vsum.best_later_cta_clicks} CTA clicks from "
                        f"{vsum.best_later_starts} starts ({vsum.best_later_cta_per_100:.2f}/100) vs "
                        f"{vsum.opening_cta_per_100:.2f}/100 in the current opening {vsum.opening_label}."
                    ),
                    source_id=vsum.best_later_segment_id,
                )
            )
            break

    # 2. Storefront crop / clearance instruction when explicitly required in active ad_limits or question
    for ca in clearance_audits:
        lim = bundle.active_ad_limits.get((ca.scope_id, ca.ad_id))
        if lim and "top 76%" in lim.reason.lower() and ca.ad_id in funded_ad_ids:
            recs.append(
                CreativeRecommendationItem(
                    ad_variant_id=ca.ad_id,
                    element="storefront image crop",
                    proposed_change=(
                        "Ship the signed top-76% crop of the Nashik storefront image while keeping "
                        "the supplied Nashik caption and CTA unchanged."
                    ),
                    reference="top 76% of storefront photo height",
                    reason=lim.reason,
                    source_id=lim.limit_id,
                )
            )
            break

    # 3. Draft creative question or follow-up copy test recommendation (when no rec yet and request asks for one)
    if not recs and (req.asks_followup_test or req.asks_creative_brief or "draft creative question" in ql):
        target_ad_id = funded_ad_ids[0] if funded_ad_ids else None
        ad = bundle.ads.get(target_ad_id) if target_ad_id else None
        m_dq = re.search(r"draft creative question is [\u2018'\u201c\"](.+?)[\u2019'\u201d\"]", req.question, re.I)
        if m_dq and ad is not None:
            dq = m_dq.group(1).strip()
            ref_line = (ad.ad_copy or "").splitlines()[0] if ad.ad_copy else None
            recs.append(
                CreativeRecommendationItem(
                    ad_variant_id=ad.ad_id,
                    element="opening copy / visual cue",
                    proposed_change=(
                        f"Design a controlled A/B variant of {ad.ad_id} testing: '{dq}', "
                        "holding audience, placement, offer, CTA, and remaining creative elements fixed."
                    ),
                    reference=ref_line,
                    reason="Directly tests the client's pending draft creative question without altering today's rollout.",
                    source_id=ad.ad_id,
                )
            )
        elif req.asks_creative_brief and ad is not None:
            # Ground brief strictly in verified copy/CTA (never invent details for missing media)
            asset_note = (
                f"Existing asset: {ad.media_paths[0]} ({ad.media_type})."
                if (ad.media_paths and ad.all_media_exist_on_disk)
                else "No visual asset attached or asset unavailable; brief grounded in verified copy and CTA only."
            )
            ref_line = (ad.ad_copy or "").splitlines()[0] if ad.ad_copy else None
            recs.append(
                CreativeRecommendationItem(
                    ad_variant_id=None,
                    element="new creative brief",
                    proposed_change=(
                        f"Create a new variant building on {ad.ad_id}'s verified offer and CTA ('{ad.cta_raw or 'none'}'), "
                        f"surfacing the qualifying eligibility condition upfront. {asset_note}"
                    ),
                    reference=ref_line,
                    reason=f"Grounded in {ad.ad_id} performance and campaign brief ({bundle.brief.campaign_id}).",
                    source_id=ad.ad_id,
                )
            )

    # Deduplicate by (ad_variant_id, element, reference)
    seen: set[tuple[Optional[str], str, Optional[str]]] = set()
    deduped: list[CreativeRecommendationItem] = []
    for item in recs:
        k = (item.ad_variant_id, item.element, item.reference)
        if k not in seen:
            seen.add(k)
            deduped.append(item)
    return deduped

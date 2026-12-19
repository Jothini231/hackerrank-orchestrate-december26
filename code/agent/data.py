"""Read-only, cutoff-enforcing data-access layer over `cleaned.sqlite`.

Hard Rule 4.2: Cutoff discipline (`<= as_of`) is enforced here in the data-access
layer before any record is returned to callers. Cumulative snapshots are never summed;
the single latest snapshot published `<= as_of` is selected without dropping pending
(`NULL`) snapshots.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from agent.schemas import (
    ABTestArmRow,
    ABTestRecord,
    AdLimitSnapshot,
    AdRecord,
    CampaignBrief,
    CaseBundle,
    DeliveryRecord,
    OutcomeSnapshot,
    PeerBenchmarkRecord,
    RequestRecord,
    ScopeRecord,
    SecondarySnapshot,
    VideoSegmentRecord,
)


class DataAccessError(RuntimeError):
    """Raised when the cleaned database cannot be opened or queried safely."""


class CaseNotFoundError(DataAccessError):
    """Raised when a requested case_id is not present in requests_clean."""


class MissingBriefError(DataAccessError):
    """Raised when a case's campaign_id has no campaign brief."""


class DataStore:
    """Read-only interface to `cleaned.sqlite` with strict `as_of` cutoff enforcement."""

    def __init__(self, cleaned_db_path: Path):
        self.db_path = Path(cleaned_db_path)
        if not self.db_path.is_file():
            raise DataAccessError(f"Cleaned SQLite database not found: {self.db_path}")

    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error as exc:
            raise DataAccessError(f"Failed to open SQLite database {self.db_path}: {exc}") from exc

    def list_case_ids(self, split: str = "scored") -> list[str]:
        """Return ordered case_ids for the given split ('scored' or 'sample')."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT case_id FROM requests_clean WHERE split = ? ORDER BY rowid ASC",
                    (split,),
                ).fetchall()
                return [r["case_id"] for r in rows]
        except sqlite3.Error as exc:
            raise DataAccessError(f"Failed to list case_ids: {exc}") from exc

    def get_request_budget(self, case_id: str) -> Optional[float]:
        """Best-effort lookup of parsed budget_usd for fallback rows (returns None if unavailable)."""
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT budget_usd_num FROM requests_clean WHERE case_id = ?",
                    (case_id,),
                ).fetchone()
                if row is None or row["budget_usd_num"] is None:
                    return None
                return float(row["budget_usd_num"])
        except (sqlite3.Error, DataAccessError, ValueError, TypeError):
            return None

    def get_case_bundle(self, case_id: str) -> CaseBundle:
        """Load all in-cutoff (`<= as_of`) evidence for a single case_id."""
        try:
            with self._connect() as conn:
                req_row = conn.execute(
                    "SELECT * FROM requests_clean WHERE case_id = ?",
                    (case_id,),
                ).fetchone()
                if req_row is None:
                    raise CaseNotFoundError(f"case_id not found: {case_id}")

                as_of: str = req_row["as_of"]
                campaign_id: str = req_row["campaign_id"]

                # Parse cutoff-filtered shared caps & question contributions
                raw_shared = json.loads(req_row["shared_cap_json"] or "[]")
                active_shared = _select_active_shared_caps(raw_shared, as_of)

                raw_qcontrib = json.loads(req_row["question_contributions_json"] or "[]")
                active_qcontrib = _select_active_question_contributions(raw_qcontrib, as_of)

                raw_uncert = req_row["uncertainty_audit_json"]
                uncert_obj = json.loads(raw_uncert) if raw_uncert else None

                request = RequestRecord(
                    case_id=req_row["case_id"],
                    campaign_id=campaign_id,
                    split=req_row["split"],
                    question=req_row["question"],
                    as_of=as_of,
                    decision_deadline=req_row["decision_deadline"],
                    budget_usd=float(req_row["budget_usd_num"]),
                    objective=req_row["objective"],
                    success_event=req_row["success_event"],
                    outcome_value_usd=req_row["outcome_value_usd_num"],
                    incentive_cost_usd=req_row["incentive_cost_usd_num"],
                    secondary_metric=req_row["secondary_metric"],
                    secondary_operator=req_row["secondary_operator"],
                    secondary_limit_pct=float(req_row["secondary_limit_pct_num"]),
                    is_indivisible_block=bool(req_row["is_indivisible_block"]),
                    is_full_budget_alternative=bool(req_row["is_full_budget_alternative"]),
                    requires_positive_net_value=bool(req_row["requires_positive_net_value"]),
                    active_shared_caps=active_shared,
                    active_question_contributions=active_qcontrib,
                    question_test_media_per_arm_usd=req_row["question_test_media_per_arm_usd"],
                    question_test_setup_fee_usd=req_row["question_test_setup_fee_usd"],
                    question_test_deadline=req_row["question_test_deadline"],
                    uncertainty_audit=uncert_obj,
                    asks_forecast=bool(req_row["asks_forecast"]),
                    asks_creative_brief=bool(req_row["asks_creative_brief"]),
                    asks_followup_test=bool(req_row["asks_followup_test"]),
                    asks_language_check=bool(req_row["asks_language_check"]),
                    asks_peer_benchmark=bool(req_row["asks_peer_benchmark"]),
                    asks_video_window=bool(req_row["asks_video_window"]),
                )

                # Brief (mandatory per Section 9.4: missing brief -> fallback)
                brief_row = conn.execute(
                    "SELECT * FROM campaign_briefs_clean WHERE campaign_id = ?",
                    (campaign_id,),
                ).fetchone()
                if brief_row is None:
                    raise MissingBriefError(f"Missing campaign brief for {campaign_id}")
                brief = CampaignBrief(**dict(brief_row))

                # Client scopes for this case
                scope_rows = conn.execute(
                    "SELECT * FROM case_scopes_clean WHERE case_id = ? ORDER BY scope_id ASC",
                    (case_id,),
                ).fetchall()
                scopes: dict[str, ScopeRecord] = {}
                for sr in scope_rows:
                    scopes[sr["scope_id"]] = ScopeRecord(
                        scope_id=sr["scope_id"],
                        case_id=sr["case_id"],
                        scope_type=sr["scope_type"],
                        country=sr["country"],
                        region=sr["region"],
                        audience=sr["audience"],
                        platform=sr["platform"],
                        channel=sr["channel"],
                        device=sr["device"],
                        os=sr["os"],
                        audience_language_raw=sr["audience_language_raw"],
                        audience_language_norm=sr["audience_language_norm"],
                        age_band=sr["age_band"],
                        age_band_norm=sr["age_band_norm"],
                        eligible=(None if sr["eligible"] is None else bool(int(sr["eligible"]))),
                        max_spend_usd=sr["max_spend_usd"],
                    )

                # Ads for this campaign (both campaign and peer)
                ad_rows = conn.execute(
                    "SELECT * FROM ads_clean WHERE campaign_id = ? ORDER BY ad_id ASC",
                    (campaign_id,),
                ).fetchall()
                ads: dict[str, AdRecord] = {}
                for ar in ad_rows:
                    ads[ar["ad_id"]] = AdRecord(
                        ad_id=ar["ad_id"],
                        campaign_id=ar["campaign_id"],
                        ad_copy=ar["ad_copy"],
                        ad_copy_language=ar["ad_copy_language"],
                        cta_raw=ar["cta_raw"],
                        cta_norm=ar["cta_norm"],
                        media_paths=json.loads(ar["media_paths_json"] or "[]"),
                        media_type=ar["media_type"],
                        all_media_exist_on_disk=bool(ar["all_media_exist_on_disk"]),
                        ad_source=ar["ad_source"],
                        brand=ar["brand"],
                    )

                excluded_counts: dict[str, int] = {
                    "delivery_report": 0,
                    "outcome_reports": 0,
                    "secondary_reports": 0,
                    "ad_limits": 0,
                    "ab_tests": 0,
                    "video_segment_metrics": 0,
                }

                scope_ids = list(scopes.keys())
                deliveries: dict[str, DeliveryRecord] = {}
                if scope_ids:
                    ph_s = ",".join("?" * len(scope_ids))
                    all_d = conn.execute(
                        f"SELECT * FROM delivery_report_clean WHERE scope_id IN ({ph_s}) ORDER BY delivery_id ASC",
                        scope_ids,
                    ).fetchall()
                    for dr in all_d:
                        if dr["delivery_date"] > as_of:
                            excluded_counts["delivery_report"] += 1
                            continue
                        deliveries[dr["delivery_id"]] = DeliveryRecord(
                            delivery_id=dr["delivery_id"],
                            scope_id=dr["scope_id"],
                            ad_id=dr["ad_id"],
                            case_id=dr["case_id"],
                            campaign_id=dr["campaign_id"],
                            ad_source=dr["ad_source"],
                            delivery_date=dr["delivery_date"],
                            impressions=int(dr["impressions"]),
                            clicks=int(dr["clicks"]),
                            interactions=(None if dr["interactions"] is None else int(dr["interactions"])),
                            video_starts=(None if dr["video_starts"] is None else int(dr["video_starts"])),
                            spend_usd=float(dr["spend_usd"]),
                            is_multi_delivery_scope_ad=bool(dr["is_multi_delivery_scope_ad"]),
                        )

                delivery_ids = list(deliveries.keys())
                latest_outcomes: dict[str, OutcomeSnapshot] = {}
                latest_funnels: dict[str, list[OutcomeSnapshot]] = defaultdict(list)
                latest_secondaries: dict[str, SecondarySnapshot] = {}
                video_segments: dict[str, list[VideoSegmentRecord]] = defaultdict(list)
                ab_tests: list[ABTestRecord] = []

                if delivery_ids:
                    ph_d = ",".join("?" * len(delivery_ids))

                    # Outcome reports: strictly reported_on <= as_of, latest snapshot per (delivery_id, event)
                    out_rows = conn.execute(
                        f"SELECT * FROM outcome_reports_clean WHERE delivery_id IN ({ph_d})",
                        delivery_ids,
                    ).fetchall()
                    out_in_cutoff: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
                    for orow in out_rows:
                        if orow["reported_on"] > as_of:
                            excluded_counts["outcome_reports"] += 1
                            continue
                        out_in_cutoff[(orow["delivery_id"], orow["event"])].append(orow)

                    for (did, ev), rows_list in out_in_cutoff.items():
                        # Latest snapshot published <= as_of (NEVER sum!)
                        latest = max(rows_list, key=lambda r: (r["reported_on"], r["report_id"]))
                        snap = OutcomeSnapshot(
                            report_id=latest["report_id"],
                            delivery_id=latest["delivery_id"],
                            event=latest["event"],
                            stage=latest["stage"],
                            count=(None if latest["count"] is None else int(latest["count"])),
                            reported_on=latest["reported_on"],
                            settles_on=latest["settles_on"],
                            measurement_definition=latest["measurement_definition"],
                            definition_category=latest["definition_category"],
                            is_non_comparable_extract=bool(latest["is_non_comparable_extract"]),
                            snapshot_seq=int(latest["snapshot_seq"]),
                            snapshot_count_for_key=int(latest["snapshot_count_for_key"]),
                        )
                        if snap.stage == "outcome" and snap.event == request.success_event:
                            latest_outcomes[did] = snap
                        elif snap.stage == "funnel":
                            latest_funnels[did].append(snap)

                    # Secondary reports: strictly metric == request.secondary_metric AND reported_on <= as_of
                    # CRITICAL: select MAX(reported_on) WITHOUT dropping numerator IS NULL (e.g. case_189!)
                    sec_rows = conn.execute(
                        f"SELECT * FROM secondary_reports_clean WHERE delivery_id IN ({ph_d}) AND metric = ?",
                        [*delivery_ids, request.secondary_metric],
                    ).fetchall()
                    sec_in_cutoff: dict[str, list[sqlite3.Row]] = defaultdict(list)
                    for srow in sec_rows:
                        if srow["reported_on"] > as_of:
                            excluded_counts["secondary_reports"] += 1
                            continue
                        sec_in_cutoff[srow["delivery_id"]].append(srow)

                    for did, rows_list in sec_in_cutoff.items():
                        latest = max(rows_list, key=lambda r: (r["reported_on"], r["report_id"]))
                        latest_secondaries[did] = SecondarySnapshot(
                            report_id=latest["report_id"],
                            delivery_id=latest["delivery_id"],
                            metric=latest["metric"],
                            numerator=(None if latest["numerator"] is None else int(latest["numerator"])),
                            denominator=(None if latest["denominator"] is None else int(latest["denominator"])),
                            window_days=int(latest["window_days"]),
                            reported_on=latest["reported_on"],
                            settles_on=latest["settles_on"],
                            delivery_date=latest["delivery_date"],
                            days_since_delivery=int(latest["days_since_delivery"]),
                            supersedes_prior_numeric_with_pending=bool(
                                latest["supersedes_prior_numeric_with_pending"]
                            ),
                            snapshot_seq=int(latest["snapshot_seq"]),
                            snapshot_count_for_key=int(latest["snapshot_count_for_key"]),
                        )

                    # Video segment metrics: reported_on <= as_of
                    vid_rows = conn.execute(
                        f"SELECT * FROM video_segment_metrics_clean WHERE delivery_id IN ({ph_d}) "
                        "ORDER BY delivery_id ASC, segment_start_ms ASC",
                        delivery_ids,
                    ).fetchall()
                    for vrow in vid_rows:
                        if vrow["reported_on"] > as_of:
                            excluded_counts["video_segment_metrics"] += 1
                            continue
                        video_segments[vrow["delivery_id"]].append(
                            VideoSegmentRecord(
                                segment_report_id=vrow["segment_report_id"],
                                delivery_id=vrow["delivery_id"],
                                segment_start_ms=int(vrow["segment_start_ms"]),
                                segment_end_ms=int(vrow["segment_end_ms"]),
                                duration_ms=int(vrow["duration_ms"]),
                                segment_start_s=float(vrow["segment_start_s"]),
                                segment_end_s=float(vrow["segment_end_s"]),
                                delivery_window_start_ms=int(vrow["delivery_window_start_ms"]),
                                delivery_window_end_ms=int(vrow["delivery_window_end_ms"]),
                                delivery_starts_at_zero=bool(vrow["delivery_starts_at_zero"]),
                                playbacks_at_start=int(vrow["playbacks_at_start"]),
                                playbacks_at_end=int(vrow["playbacks_at_end"]),
                                cta_clicks=(None if vrow["cta_clicks"] is None else int(vrow["cta_clicks"])),
                                reported_on=vrow["reported_on"],
                            )
                        )

                    # A/B tests: reported_on <= as_of
                    arm_rows_db = conn.execute(
                        f"SELECT * FROM ab_test_arms_clean WHERE delivery_id IN ({ph_d}) "
                        "ORDER BY comparison_id ASC, arm_id ASC, delivery_id ASC",
                        delivery_ids,
                    ).fetchall()
                    comp_ids_seen: set[str] = set()
                    arms_by_comp: dict[str, list[ABTestArmRow]] = defaultdict(list)
                    for arow in arm_rows_db:
                        if arow["reported_on"] > as_of:
                            excluded_counts["ab_tests"] += 1
                            continue
                        comp_ids_seen.add(arow["comparison_id"])
                        arms_by_comp[arow["comparison_id"]].append(
                            ABTestArmRow(
                                comparison_id=arow["comparison_id"],
                                arm_id=arow["arm_id"],
                                delivery_id=arow["delivery_id"],
                                scope_id=arow["scope_id"],
                                ad_id=arow["ad_id"],
                                assignment_method=arow["assignment_method"],
                                changed_element=arow["changed_element"],
                                held_fixed=arow["held_fixed"],
                                reported_on=arow["reported_on"],
                            )
                        )

                    if comp_ids_seen:
                        ph_c = ",".join("?" * len(comp_ids_seen))
                        comp_rows = conn.execute(
                            f"SELECT * FROM ab_tests_clean WHERE comparison_id IN ({ph_c}) ORDER BY comparison_id ASC",
                            sorted(comp_ids_seen),
                        ).fetchall()
                        for crow in comp_rows:
                            if crow["reported_on"] > as_of:
                                continue
                            ab_tests.append(
                                ABTestRecord(
                                    comparison_id=crow["comparison_id"],
                                    case_id=crow["case_id"],
                                    arm_01_ad_id=crow["arm_01_ad_id"],
                                    arm_02_ad_id=crow["arm_02_ad_id"],
                                    arm_01_deliveries=json.loads(crow["arm_01_deliveries_json"] or "[]"),
                                    arm_02_deliveries=json.loads(crow["arm_02_deliveries_json"] or "[]"),
                                    same_scope=bool(crow["same_scope"]),
                                    all_deliveries_eligible=bool(crow["all_deliveries_eligible"]),
                                    is_multi_delivery=bool(crow["is_multi_delivery"]),
                                    poolability=crow["poolability"],
                                    poolability_reason=crow["poolability_reason"],
                                    diff_copy=bool(crow["diff_copy"]),
                                    diff_cta=bool(crow["diff_cta"]),
                                    diff_media=bool(crow["diff_media"]),
                                    diff_video_window=bool(crow["diff_video_window"]),
                                    diff_copy_language=bool(crow["diff_copy_language"]),
                                    multi_change_in_text=bool(crow["multi_change_in_text"]),
                                    is_isolating=bool(crow["is_isolating"]),
                                    isolation_reason=crow["isolation_reason"],
                                    reported_on=crow["reported_on"],
                                    arm_rows=arms_by_comp.get(crow["comparison_id"], []),
                                )
                            )

                # Ad limits: strictly reported_on <= as_of; separate active (effective_on <= as_of) vs future_release
                active_ad_limits: dict[tuple[str, str], AdLimitSnapshot] = {}
                future_ad_limits: dict[tuple[str, str], list[AdLimitSnapshot]] = defaultdict(list)
                if scope_ids:
                    ph_s = ",".join("?" * len(scope_ids))
                    lim_rows = conn.execute(
                        f"SELECT * FROM ad_limits_clean WHERE scope_id IN ({ph_s})",
                        scope_ids,
                    ).fetchall()
                    active_candidates: dict[tuple[str, str], list[AdLimitSnapshot]] = defaultdict(list)
                    for lrow in lim_rows:
                        if lrow["reported_on"] > as_of:
                            excluded_counts["ad_limits"] += 1
                            continue
                        snap = AdLimitSnapshot(
                            limit_id=lrow["limit_id"],
                            scope_id=lrow["scope_id"],
                            ad_id=lrow["ad_id"],
                            max_spend_usd=lrow["max_spend_usd"],
                            remaining_capacity=(
                                None if lrow["remaining_capacity"] is None else int(lrow["remaining_capacity"])
                            ),
                            effective_on=lrow["effective_on"],
                            reported_on=lrow["reported_on"],
                            reason=lrow["reason"],
                            limit_type=lrow["limit_type"],
                            is_indivisible_block=bool(lrow["is_indivisible_block"]),
                            indivisible_block_price_usd=lrow["indivisible_block_price_usd"],
                            parsed_contribution_usd=lrow["parsed_contribution_usd"],
                            is_next_cycle_revision=bool(lrow["is_next_cycle_revision"]),
                            is_superseded_draft=bool(lrow["is_superseded_draft"]),
                            has_creative_clearance_rule=bool(lrow["has_creative_clearance_rule"]),
                            parsed_test_slots=json.loads(lrow["parsed_test_quote_json"] or "[]"),
                            parse_status=lrow["parse_status"],
                        )
                        key = (snap.scope_id, snap.ad_id)
                        if snap.effective_on <= as_of:
                            active_candidates[key].append(snap)
                        else:
                            future_ad_limits[key].append(snap)

                    for key, cands in active_candidates.items():
                        # Latest effective_on <= as_of, tie-break reported_on, limit_id
                        active_ad_limits[key] = max(
                            cands, key=lambda x: (x.effective_on, x.reported_on, x.limit_id)
                        )

                # Peer benchmarks for this campaign (cutoff <= as_of)
                peer_rows = conn.execute(
                    "SELECT * FROM peer_benchmarks_clean WHERE campaign_id = ? "
                    "AND delivery_date <= ? AND (outcome_reported_on IS NULL OR outcome_reported_on <= ?) "
                    "ORDER BY delivery_id ASC",
                    (campaign_id, as_of, as_of),
                ).fetchall()
                peer_benchmarks = [PeerBenchmarkRecord(**dict(pr)) for pr in peer_rows]

                return CaseBundle(
                    request=request,
                    brief=brief,
                    scopes=scopes,
                    ads=ads,
                    deliveries=deliveries,
                    latest_outcomes=latest_outcomes,
                    latest_funnels=dict(latest_funnels),
                    latest_secondaries=latest_secondaries,
                    active_ad_limits=active_ad_limits,
                    future_ad_limits=dict(future_ad_limits),
                    ab_tests=ab_tests,
                    video_segments=dict(video_segments),
                    peer_benchmarks=peer_benchmarks,
                    cutoff_excluded_counts=excluded_counts,
                )
        except DataAccessError:
            raise
        except sqlite3.Error as exc:
            raise DataAccessError(f"SQLite error while loading {case_id}: {exc}") from exc


def _select_active_shared_caps(raw_shared: list[dict[str, Any]], as_of: str) -> list[dict[str, Any]]:
    by_pair: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for item in raw_shared:
        if item.get("effective_on", "9999-99-99") <= as_of:
            pair_key = tuple(sorted(item["ad_ids"]))
            by_pair[pair_key].append(item)
    return [max(items, key=lambda x: x["effective_on"]) for items in by_pair.values()]


def _select_active_question_contributions(raw_qcontrib: list[dict[str, Any]], as_of: str) -> dict[str, float]:
    by_ad: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in raw_qcontrib:
        if item.get("effective_on", "9999-99-99") <= as_of:
            by_ad[item["ad_id"]].append(item)
    return {
        ad_id: float(max(items, key=lambda x: x["effective_on"])["contribution_usd"])
        for ad_id, items in by_ad.items()
    }

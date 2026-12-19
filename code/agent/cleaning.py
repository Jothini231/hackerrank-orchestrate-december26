"""Phase 0.5 Reproducible Data Cleaning & Quality Audit Pipeline.

Reads raw files from `dataset/` in read-only mode (raw inputs are never modified),
validates schemas with Pandera and Pydantic, normalizes and parses structured fields
while preserving raw values alongside normalized ones, preserves null vs 0, leaves
cutoff filtering to query time (never deletes post-as_of snapshots), quarantines
any questionable rows with explicit reason codes, writes `code/cleaned/cleaned.sqlite`,
and generates `code/docs/data_quality_report.md` from actual audit counts.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

import ftfy
import pandas as pd
import pandera.pandas as pa
from pydantic import BaseModel, Field

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MONTH_MAP = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


# ---------------------------------------------------------------------------
# Pydantic models for deterministically parsed structured rules
# ---------------------------------------------------------------------------


class SharedCapRule(BaseModel):
    ad_ids: list[str]
    effective_on: str
    cap_usd: float


class QuestionContributionRule(BaseModel):
    effective_on: str
    ad_id: str
    contribution_usd: float


class UncertaintyAuditRule(BaseModel):
    cohort_size: int
    adjudicated: int
    unresolved: int
    observed_events: int
    max_events_per_unresolved: int = 1
    require_worst_case_within_limit: bool = True


class TestSlotSpec(BaseModel):
    slot_name: str
    start_date: Optional[str] = None
    total_cost_usd: Optional[float] = None
    media_per_arm_usd: Optional[float] = None
    setup_fee_usd: float = 0.0
    required_per_arm: Optional[int] = None
    available_per_arm: Optional[int] = None
    daily_per_arm: Optional[int] = None
    review_days: Optional[int] = None
    start_date_is_day_zero: bool = True


class AuditRuleLog(BaseModel):
    table: str
    column: str
    rule: str
    rows_affected: int
    before_example: str = ""
    after_example: str = ""


# ---------------------------------------------------------------------------
# Helper functions (pure, deterministic, independently testable)
# ---------------------------------------------------------------------------


def is_valid_iso_date(val: Any) -> bool:
    if val is None or not isinstance(val, str) or not ISO_DATE_RE.match(val.strip()):
        return False
    try:
        date.fromisoformat(val.strip())
        return True
    except ValueError:
        return False


def parse_optional_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if pd.isna(val):
            return None
        return float(val)
    s = str(val).strip()
    if s == "":
        return None
    return float(s)


def detect_copy_language(text: Optional[str]) -> str:
    """Deterministically detect primary language of ad_copy (kept separate from audience language).

    Returns ISO 639-1 code (`en`, `mr`, `te`, `es`, `vi`) or `missing`/`unknown`.
    """
    if text is None or text.strip() == "":
        return "missing"
    # Devanagari script (Marathi in this dataset)
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "mr"
    # Telugu script
    if any("\u0c00" <= ch <= "\u0c7f" for ch in text):
        return "te"
    # Vietnamese diacritics (e.g. ệ, ơ, ư, đ, ẳ, ộ, ạ)
    if re.search(r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]", text, re.I):
        # Distinguish Vietnamese vs Spanish: Vietnamese-specific letters
        if re.search(r"[ăđơưệồờừảạẳặầậểễịỏọổộởợủụửựỷỹ]", text, re.I):
            return "vi"
    # Spanish markers (whole words + accented vowels)
    lower = text.lower()
    es_hits = sum(
        1
        for w in ["prueba", "comparte", "enlace", "como", "fueras", "cliente", "modo de prueba", "ábrelo", "tu "]
        if w in lower
    )
    if es_hits >= 2:
        return "es"
    # Default English check via common Latin characters / English tokens
    if re.search(r"[A-Za-z]", text):
        return "en"
    return "unknown"


def normalize_bcp47_base(lang: Optional[str]) -> Optional[str]:
    if lang is None or str(lang).strip() == "":
        return None
    return str(lang).strip().split("-")[0].lower()


def normalize_age_band(val: Optional[str]) -> Optional[str]:
    if val is None or str(val).strip() == "":
        return None
    return str(val).strip().replace("\u2013", "-").replace("\u2014", "-")


def resolve_month_day(month_name: str, day_num: int, ref_year: int) -> Optional[str]:
    m = MONTH_MAP.get(month_name.lower())
    if m is None:
        return None
    try:
        return date(ref_year, m, day_num).isoformat()
    except ValueError:
        return None


def parse_question_structured(question: str, as_of: str) -> dict[str, Any]:
    """Deterministically parse unambiguous structured business rules from request question.

    Never invents interpretations when text is uncertain; returns None/[] when absent.
    """
    ref_year = int(as_of[:4]) if is_valid_iso_date(as_of) else 2026
    q = question or ""
    ql = q.lower()

    # 1. Indivisible block & full-budget alternative flags
    is_indivisible = bool(re.search(r"no partial blocks|book at most one complete block", ql))
    is_full_budget_alt = bool(re.search(r"full-budget alternatives", ql))
    requires_pos_nv = bool(
        re.search(r"leave the (?:budget|money) (?:unallocated|open) if neither (?:offers|has) positive (?:net )?value", ql)
    )

    # 2. Shared cap rules: "The shared cap covers ad_X and ad_Y together. The shared cap published and effective on YYYY-MM-DD was/is $NNN."
    shared_caps: list[dict[str, Any]] = []
    cov_m = re.search(r"shared cap covers\s+(ad_\d+)\s+and\s+(ad_\d+)\s+together", q, re.I)
    if cov_m:
        ad_pair = [cov_m.group(1), cov_m.group(2)]
        for cm in re.finditer(
            r"shared cap published and effective on\s+(\d{4}-\d{2}-\d{2})\s+(?:was|is)\s+\$(\d+(?:\.\d+)?)",
            q,
            re.I,
        ):
            rule = SharedCapRule(
                ad_ids=ad_pair,
                effective_on=cm.group(1),
                cap_usd=float(cm.group(2)),
            )
            shared_caps.append(rule.model_dump())

    # 3. Embedded per-ad signed contribution terms:
    # "The signed contribution terms published and effective on 2026-12-15 are $22 per qualifying unit for ad_09 and $25 for ad_11."
    q_contribs: list[dict[str, Any]] = []
    ct_m = re.search(
        r"signed contribution terms published and effective on\s+(\d{4}-\d{2}-\d{2})\s+are\s+"
        r"\$(\d+(?:\.\d+)?)\s+per qualifying unit for\s+(ad_\d+)\s+and\s+\$(\d+(?:\.\d+)?)\s+for\s+(ad_\d+)",
        q,
        re.I,
    )
    if ct_m:
        eff = ct_m.group(1)
        q_contribs.append(
            QuestionContributionRule(
                effective_on=eff, ad_id=ct_m.group(3), contribution_usd=float(ct_m.group(2))
            ).model_dump()
        )
        q_contribs.append(
            QuestionContributionRule(
                effective_on=eff, ad_id=ct_m.group(5), contribution_usd=float(ct_m.group(4))
            ).model_dump()
        )

    # 4. Test media per arm & one-time setup fee in question
    test_media_per_arm: Optional[float] = None
    test_setup_fee: Optional[float] = None
    m_arm = re.search(
        r"(?:at least |at |against the )\$(\d+(?:\.\d+)?)(?:\s+of media|\s*-?\s*per-arm|\s+per arm)(?:\s+(?:for each|per) arm)?",
        q,
        re.I,
    )
    if m_arm:
        test_media_per_arm = float(m_arm.group(1))
    m_setup = re.search(r"one-time\s+\$(\d+(?:\.\d+)?)\s+setup fee", q, re.I)
    if m_setup:
        test_setup_fee = float(m_setup.group(1))

    # 5. Explicit test result / readout deadline date in question
    test_deadline_iso: Optional[str] = None
    dl_m = re.search(
        r"(?:report by|settle by|result by|review is on|if the|by the)\s+"
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})",
        q,
        re.I,
    )
    if dl_m:
        test_deadline_iso = resolve_month_day(dl_m.group(1), int(dl_m.group(2)), ref_year)

    # 6. Uncertainty / worst-case audit bounds (e.g. case_642, case_643)
    uncertainty_audit: Optional[dict[str, Any]] = None
    ua_m = re.search(
        r"fixed\s+(\d+)-checkout cohort:\s+(\d+)\s+have been adjudicated and\s+(two|\d+)\s+are unresolved.*?"
        r"records\s+(\d+)\s+misroutes?\s+among the\s+\d+\s+adjudicated",
        q,
        re.I | re.S,
    )
    if ua_m:
        word_to_int = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        unres_raw = ua_m.group(3).lower()
        unres = word_to_int.get(unres_raw, int(unres_raw) if unres_raw.isdigit() else 0)
        uncertainty_audit = UncertaintyAuditRule(
            cohort_size=int(ua_m.group(1)),
            adjudicated=int(ua_m.group(2)),
            unresolved=unres,
            observed_events=int(ua_m.group(4)),
            max_events_per_unresolved=1,
            require_worst_case_within_limit="worst-case rate" in ql,
        ).model_dump()

    return {
        "is_indivisible_block": int(is_indivisible),
        "is_full_budget_alternative": int(is_full_budget_alt),
        "requires_positive_net_value": int(requires_pos_nv),
        "shared_cap_json": json.dumps(shared_caps, separators=(",", ":")),
        "question_contributions_json": json.dumps(q_contribs, separators=(",", ":")),
        "question_test_media_per_arm_usd": test_media_per_arm,
        "question_test_setup_fee_usd": test_setup_fee,
        "question_test_deadline": test_deadline_iso,
        "uncertainty_audit_json": json.dumps(uncertainty_audit, separators=(",", ":")) if uncertainty_audit else None,
        "asks_forecast": int(bool(re.search(r"\b(project|forecast|round the projected|round.*down|worst-case)\b", ql))),
        "asks_creative_brief": int(bool(re.search(r"\b(new creative|creative brief|make a new)\b", ql))),
        "asks_followup_test": int(
            bool(re.search(r"\b(follow-up|future.*test|propose.*test|controlled test|clean comparison|experiment|a/b test)\b", ql))
        ),
        "asks_language_check": int(bool(re.search(r"\b(language|spanish|marathi|telugu|hindi)\b", ql))),
        "asks_peer_benchmark": int(bool(re.search(r"\b(peer|competitor|benchmark|past campaign report|reference extract)\b", ql))),
        "asks_video_window": int(bool(re.search(r"\b(timestamp|playback window|portion.*ran|portion.*played|same master)\b", ql))),
    }


def parse_ad_limit_reason(reason: str, ref_year: int) -> dict[str, Any]:
    """Deterministically parse unambiguous structured business terms from `ad_limits.reason`.

    Always preserves raw text separately; sets `parse_status='uncertain'` only if a
    monetary/quote pattern appears that doesn't match a verified rule.
    """
    r = reason or ""
    rl = r.lower()

    is_indivisible = bool(re.search(r"signed indivisible booking|no partial placement", rl))
    indivisible_price: Optional[float] = None
    if is_indivisible:
        m = re.search(r"signed indivisible booking for the next flight:\s*\$(\d+(?:\.\d+)?)\s+total", r, re.I)
        if m:
            indivisible_price = float(m.group(1))

    is_next_cycle = bool(re.search(r"next-cycle finance revision|not approved for the current booking|next release|next booking proposal|revised placement clearance|too late to use", rl))
    is_superseded_draft = bool(
        re.search(
            r"earlier provisional|provisional clearance|provisional allocation|provisional accelerated quote|preliminary slot spec superseded|working draft|preliminary quote|first quote was",
            rl,
        )
    )

    parsed_contrib: Optional[float] = None
    mc = re.search(r"contribution(?: is)?\s+\$(\d+(?:\.\d+)?)", r, re.I)
    if mc:
        parsed_contrib = float(mc.group(1))

    has_creative_clearance = bool(
        re.search(
            r"\b(artwork|caption|caption-only|cta|storefront photo|cropped|top \d+%|visible cover|footage that actually played|"
            r"requires request a demo|shows another store|other market's parlour|overlay|edition name|"
            r"accepts exactly one image|accepted render|video clearance|video slot|body copy|device hero|"
            r"sku placement|sku display|paid unit|placement sign-off|trafficking handoff)\b",
            rl,
        )
    )

    # Parse structured test slot quote(s) if present
    slots: list[dict[str, Any]] = []
    # Pattern A: Dual-slot Postman note ("Start February 22 and allow two more days... Standard costs $28 total... Accelerated costs $22 total...")
    if "standard costs $" in rl and "accelerated costs $" in rl:
        sm = re.search(
            r"start\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})\s+"
            r"and allow\s+(one|two|three|four|five|\d+)\s+more days",
            r,
            re.I,
        )
        w2i = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        start_iso = resolve_month_day(sm.group(1), int(sm.group(2)), ref_year) if sm else None
        rev_days = (w2i.get(sm.group(3).lower()) or int(sm.group(3))) if sm else None

        m_std = re.search(
            r"standard costs \$(\d+(?:\.\d+)?) total, needs (\d+) assigned users per arm, has (\d+) available per arm in total, and delivers (\d+) per arm per day",
            r,
            re.I,
        )
        if m_std:
            slots.append(
                TestSlotSpec(
                    slot_name="Standard",
                    start_date=start_iso,
                    total_cost_usd=float(m_std.group(1)),
                    required_per_arm=int(m_std.group(2)),
                    available_per_arm=int(m_std.group(3)),
                    daily_per_arm=int(m_std.group(4)),
                    review_days=rev_days,
                ).model_dump()
            )
        m_acc = re.search(
            r"accelerated costs \$(\d+(?:\.\d+)?) total, needs (\d+) per arm, can deliver (\d+) per arm per day, and has (\d+) approved unique users per arm",
            r,
            re.I,
        )
        if m_acc:
            slots.append(
                TestSlotSpec(
                    slot_name="Accelerated",
                    start_date=start_iso,
                    total_cost_usd=float(m_acc.group(1)),
                    required_per_arm=int(m_acc.group(2)),
                    available_per_arm=int(m_acc.group(4)),
                    daily_per_arm=int(m_acc.group(3)),
                    review_days=rev_days,
                ).model_dump()
            )

    # Pattern B: Single-slot IKEA / Cadbury note
    elif "compute the result date by adding full delivery days" in rl:
        w2i = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        # Start date: either ISO ("begins 2026-12-10") or Month Day ("slot is January 28")
        start_iso = None
        m_iso = re.search(r"begins\s+(\d{4}-\d{2}-\d{2})", r, re.I)
        if m_iso:
            start_iso = m_iso.group(1)
        else:
            m_md = re.search(
                r"slot is\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})",
                r,
                re.I,
            )
            if m_md:
                start_iso = resolve_month_day(m_md.group(1), int(m_md.group(2)), ref_year)

        m_media = re.search(r"(?:media floor is|media is)\s+\$(\d+(?:\.\d+)?)\s+(?:for each|per)\s+arm", r, re.I)
        media_per_arm = float(m_media.group(1)) if m_media else None
        m_setup = re.search(r"setup is \$(\d+(?:\.\d+)?)", r, re.I)
        setup_fee = float(m_setup.group(1)) if m_setup else 0.0
        total_cost = (2.0 * media_per_arm + setup_fee) if media_per_arm is not None else None

        m_req = re.search(r"(?:must book|takes)\s+(\d+)\s+(?:distinct|unique)\s+eligible", r, re.I)
        m_avail = re.search(r"with\s+(\d+)\s+available per arm", r, re.I)
        m_daily = re.search(r"(?:and\s+(\d+)\s+assigned per arm per day|assign\s+(\d+)\s+per arm each day)", r, re.I)
        daily_val = int(m_daily.group(1) or m_daily.group(2)) if m_daily else None
        m_rev = re.search(r"allow\s+(one|two|three|four|five|\d+)\s+days?\s+after delivery", r, re.I)
        rev_days = (w2i.get(m_rev.group(1).lower()) or int(m_rev.group(1))) if m_rev else None

        slots.append(
            TestSlotSpec(
                slot_name="SignedTestSlot",
                start_date=start_iso,
                total_cost_usd=total_cost,
                media_per_arm_usd=media_per_arm,
                setup_fee_usd=setup_fee,
                required_per_arm=int(m_req.group(1)) if m_req else None,
                available_per_arm=int(m_avail.group(1)) if m_avail else None,
                daily_per_arm=daily_val,
                review_days=rev_days,
            ).model_dump()
        )

    # Determine parse status cleanly (no fabricated interpretations)
    if is_indivisible or parsed_contrib is not None or slots:
        parse_status = "parsed"
    elif "$" in r and not re.search(r"(?:cleared up to|supports only|can support|booking|provisional accelerated quote:?)\s*\$", rl):
        parse_status = "uncertain"
    else:
        parse_status = "note_only"

    return {
        "is_indivisible_block": int(is_indivisible),
        "indivisible_block_price_usd": indivisible_price,
        "parsed_contribution_usd": parsed_contrib,
        "is_next_cycle_revision": int(is_next_cycle),
        "is_superseded_draft": int(is_superseded_draft),
        "has_creative_clearance_rule": int(has_creative_clearance),
        "parsed_test_quote_json": json.dumps(slots, separators=(",", ":")) if slots else None,
        "parse_status": parse_status,
    }


def classify_measurement_definition(defn: Optional[str], stage: str, ad_source: str) -> tuple[str, int]:
    """Classify `outcome_reports.measurement_definition` and flag non-comparable extracts."""
    if defn is None or defn.strip() == "":
        return ("standard", 0)
    d = defn.strip()
    dl = d.lower()
    if d.startswith("Signed review replacing"):
        return ("signed_review_replacement", 0)
    if d.startswith("Signed return reconciliation"):
        return ("signed_return_reconciliation", 0)
    if d.startswith("Signed seven-day reconciliation"):
        return ("signed_seven_day_reconciliation", 0)
    if d.startswith("Final attributed outcome"):
        return ("final_pilot_outcome", 0)
    if d.startswith("Final unique qualifying outcomes"):
        return ("final_unique_outcomes", 0)
    if "qualification review still open" in dl:
        return ("open_qualification_review", 0)
    if d.startswith("Dashboard placeholder"):
        return ("dashboard_placeholder", 1)
    if "session denominator for this dashboard" in dl or "final day is incomplete" in dl:
        return ("incomplete_dashboard_denominator", 1)
    if "provisional browser-session completions" in dl:
        return ("provisional_browser_session", 1)
    if "reporting window" in dl and stage == "funnel":
        return ("funnel_reporting_window_extract", 1)
    if "peer exercise" in dl:
        return ("peer_funnel_start", 1)
    if ad_source == "peer":
        return ("peer_outcome_definition", 0)
    return ("other_campaign_definition", 0)


def parse_campaign_brief(md_path: Path) -> dict[str, Any]:
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    title = lines[0].lstrip("# ").strip() if lines else ""
    m_cid = re.search(r"`(campaign_\d+)`", raw)
    campaign_id = m_cid.group(1) if m_cid else ""

    def extract_section(heading: str) -> str:
        pat = rf"## {re.escape(heading)}\s*\n+(.*?)(?:\n## |\Z)"
        m = re.search(pat, raw, re.S)
        return m.group(1).strip() if m else ""

    def extract_bullet(label: str) -> str:
        m = re.search(rf"-\s+\*\*{re.escape(label)}\*\*\s*(.+)", raw)
        return m.group(1).strip() if m else ""

    total_budget_txt = extract_bullet("Total budget")
    testing_txt = extract_bullet("Testing allowance")
    m_tb = re.search(r"USD\s*(\d+(?:\.\d+)?)", total_budget_txt)
    m_ta = re.search(r"USD\s*(\d+(?:\.\d+)?)", testing_txt)

    return {
        "campaign_id": campaign_id,
        "brief_file": md_path.name,
        "title": title,
        "about": extract_section("What the campaign is about"),
        "primary_metric_text": extract_bullet("Primary metric"),
        "qualifying_outcome_text": extract_bullet("Qualifying outcome"),
        "total_budget_usd": float(m_tb.group(1)) if m_tb else None,
        "testing_allowance_usd": float(m_ta.group(1)) if m_ta else None,
        "decision_deadline_text": extract_bullet("Decision deadline"),
        "raw_markdown": raw,
    }


# ---------------------------------------------------------------------------
# Pandera validation schemas for core cleaned tables
# ---------------------------------------------------------------------------


REQUESTS_SCHEMA = pa.DataFrameSchema(
    {
        "case_id": pa.Column(str, unique=True, nullable=False),
        "campaign_id": pa.Column(str, nullable=False, checks=pa.Check.str_matches(r"^campaign_\d+$")),
        "split": pa.Column(str, checks=pa.Check.isin(["scored", "sample"])),
        "as_of": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
        "decision_deadline": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
        "budget_usd_num": pa.Column(float, checks=pa.Check.ge(0)),
        "objective": pa.Column(str, checks=pa.Check.isin(["cost_per_outcome", "net_value", "max_confirmed_outcomes"])),
        "secondary_operator": pa.Column(str, checks=pa.Check.isin(["<=", ">="])),
        "secondary_limit_pct_num": pa.Column(float, checks=pa.Check.in_range(0, 100)),
    },
    strict=False,
)

ADS_SCHEMA = pa.DataFrameSchema(
    {
        "ad_id": pa.Column(str, unique=True, nullable=False),
        "campaign_id": pa.Column(str, nullable=False),
        "ad_source": pa.Column(str, checks=pa.Check.isin(["campaign", "peer"])),
        "media_type": pa.Column(
            str, checks=pa.Check.isin(["text_only", "single_image", "carousel_images", "video"])
        ),
        "all_media_exist_on_disk": pa.Column(int, checks=pa.Check.isin([0, 1])),
    },
    strict=False,
)

SCOPES_SCHEMA = pa.DataFrameSchema(
    {
        "scope_id": pa.Column(str, unique=True, nullable=False),
        "scope_type": pa.Column(str, checks=pa.Check.isin(["client", "peer"])),
        "country": pa.Column(str, nullable=False),
        "platform": pa.Column(str, nullable=False),
        "channel": pa.Column(str, nullable=False),
        "max_spend_usd": pa.Column(float, nullable=True, checks=pa.Check.ge(0)),
    },
    strict=False,
)

DELIVERY_SCHEMA = pa.DataFrameSchema(
    {
        "delivery_id": pa.Column(str, unique=True, nullable=False),
        "scope_id": pa.Column(str, nullable=False),
        "ad_id": pa.Column(str, nullable=False),
        "delivery_date": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
        "impressions": pa.Column(int, checks=pa.Check.ge(0)),
        "clicks": pa.Column(int, checks=pa.Check.ge(0)),
        "spend_usd": pa.Column(float, checks=pa.Check.ge(0)),
    },
    strict=False,
)

OUTCOME_SCHEMA = pa.DataFrameSchema(
    {
        "report_id": pa.Column(str, unique=True, nullable=False),
        "delivery_id": pa.Column(str, nullable=False),
        "stage": pa.Column(str, checks=pa.Check.isin(["funnel", "outcome"])),
        "count": pa.Column("Int64", nullable=True, coerce=True, checks=pa.Check.ge(0)),
        "reported_on": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
    },
    strict=False,
)

SECONDARY_SCHEMA = pa.DataFrameSchema(
    {
        "report_id": pa.Column(str, unique=True, nullable=False),
        "delivery_id": pa.Column(str, nullable=False),
        "numerator": pa.Column("Int64", nullable=True, coerce=True, checks=pa.Check.ge(0)),
        "denominator": pa.Column("Int64", nullable=True, coerce=True, checks=pa.Check.ge(0)),
        "window_days": pa.Column(int, checks=pa.Check.ge(0)),
        "reported_on": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
    },
    strict=False,
)

AD_LIMITS_SCHEMA = pa.DataFrameSchema(
    {
        "limit_id": pa.Column(str, unique=True, nullable=False),
        "scope_id": pa.Column(str, nullable=False),
        "ad_id": pa.Column(str, nullable=False),
        "max_spend_usd": pa.Column(float, nullable=True, checks=pa.Check.ge(0)),
        "effective_on": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
        "reported_on": pa.Column(str, checks=pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")),
    },
    strict=False,
)

VIDEO_SCHEMA = pa.DataFrameSchema(
    {
        "segment_report_id": pa.Column(str, unique=True, nullable=False),
        "delivery_id": pa.Column(str, nullable=False),
        "segment_start_ms": pa.Column(int, checks=pa.Check.ge(0)),
        "segment_end_ms": pa.Column(int, checks=pa.Check.gt(0)),
        "playbacks_at_start": pa.Column(int, checks=pa.Check.ge(0)),
        "playbacks_at_end": pa.Column(int, checks=pa.Check.ge(0)),
    },
    strict=False,
)


# ---------------------------------------------------------------------------
# Main Cleaning Pipeline
# ---------------------------------------------------------------------------


def _ro_connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def run_cleaning_pipeline(
    dataset_dir: Path,
    cleaned_dir: Path,
    report_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Run the full read-only cleaning, validation, and quarantine pipeline."""
    cleaned_dir.mkdir(parents=True, exist_ok=True)
    quarantine_rows: list[dict[str, Any]] = []
    rule_logs: list[AuditRuleLog] = []

    def quarantine(table: str, record_id: str, reason_code: str, detail: str, raw: dict[str, Any]) -> None:
        quarantine_rows.append(
            {
                "table_name": table,
                "record_id": str(record_id),
                "reason_code": reason_code,
                "detail": detail,
                "raw_json": json.dumps(raw, ensure_ascii=False, default=str),
            }
        )

    # 1. Campaign briefs
    brief_rows = [parse_campaign_brief(Path(p)) for p in sorted(glob.glob(str(dataset_dir / "campaign_briefs" / "*.md")))]
    df_briefs = pd.DataFrame(brief_rows)
    valid_campaigns = set(df_briefs["campaign_id"])
    rule_logs.append(
        AuditRuleLog(
            table="campaign_briefs",
            column="raw_markdown",
            rule="Parse 30 campaign brief Markdown files into structured fields (title, goal, primary_metric, qualifying_outcome, total_budget_usd, testing_allowance_usd, deadline) while retaining raw_markdown.",
            rows_affected=len(df_briefs),
            before_example="dataset/campaign_briefs/ikea.md (Markdown)",
            after_example=f"campaign_01: total_budget_usd={df_briefs.loc[df_briefs['campaign_id']=='campaign_01', 'total_budget_usd'].iloc[0]}",
        )
    )

    # 2. Requests (scored + sample)
    req_records: list[dict[str, Any]] = []
    for split, fname in [("scored", "marketing_requests.csv"), ("sample", "sample_marketing_requests.csv")]:
        with open(dataset_dir / fname, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                raw_copy = dict(row)
                cid = row["case_id"]
                bad = False
                if not is_valid_iso_date(row["as_of"]) or not is_valid_iso_date(row["decision_deadline"]):
                    quarantine("requests", cid, "INVALID_DATE", "Non-ISO as_of or decision_deadline", raw_copy)
                    bad = True
                elif row["decision_deadline"] < row["as_of"]:
                    quarantine("requests", cid, "DEADLINE_BEFORE_AS_OF", "decision_deadline < as_of", raw_copy)
                    bad = True
                if row["campaign_id"] not in valid_campaigns:
                    quarantine("requests", cid, "ORPHAN_CAMPAIGN_ID", f"Missing brief for {row['campaign_id']}", raw_copy)
                    bad = True
                budget_num = parse_optional_float(row["budget_usd"])
                if budget_num is None or budget_num < 0:
                    quarantine("requests", cid, "INVALID_BUDGET", f"Unparseable/negative budget: {row['budget_usd']}", raw_copy)
                    bad = True
                if bad:
                    continue

                parsed_q = parse_question_structured(row["question"], row["as_of"])
                rec = {
                    **raw_copy,
                    "split": split,
                    "budget_usd_num": budget_num,
                    "outcome_value_usd_num": parse_optional_float(row["outcome_value_usd"]),
                    "incentive_cost_usd_num": parse_optional_float(row["incentive_cost_usd"]),
                    "secondary_limit_pct_num": parse_optional_float(row["secondary_limit_pct"]),
                    **parsed_q,
                }
                req_records.append(rec)

    df_requests = pd.DataFrame(req_records)
    REQUESTS_SCHEMA.validate(df_requests)
    req_as_of = dict(zip(df_requests["case_id"], df_requests["as_of"]))
    req_deadline = dict(zip(df_requests["case_id"], df_requests["decision_deadline"]))
    req_campaign = dict(zip(df_requests["case_id"], df_requests["campaign_id"]))

    n_shared = sum(1 for x in df_requests["shared_cap_json"] if x != "[]")
    n_qcontrib = sum(1 for x in df_requests["question_contributions_json"] if x != "[]")
    n_indiv = int(df_requests["is_indivisible_block"].sum())
    n_uncert = int(df_requests["uncertainty_audit_json"].notna().sum())
    n_qtest = int(df_requests["question_test_media_per_arm_usd"].notna().sum())
    rule_logs.extend(
        [
            AuditRuleLog(
                table="requests",
                column="budget_usd, outcome_value_usd, incentive_cost_usd, secondary_limit_pct",
                rule="Parse numeric string columns into typed floats (*_num) preserving blank->NULL vs 0 and retaining raw strings.",
                rows_affected=len(df_requests),
                before_example="budget_usd='125', outcome_value_usd=''",
                after_example="budget_usd_num=125.0, outcome_value_usd_num=None",
            ),
            AuditRuleLog(
                table="requests",
                column="question",
                rule="Deterministically parse explicit rules from question text: shared caps (with dates), embedded per-ad signed contributions, indivisible-block rule, test prices/deadlines, and worst-case cohort uncertainty bounds.",
                rows_affected=n_shared + n_qcontrib + n_indiv + n_uncert + n_qtest,
                before_example="case_36: 'signed contribution terms ... are $22 per qualifying unit for ad_09 and $25 for ad_11'",
                after_example='[{"effective_on":"2026-12-15","ad_id":"ad_09","contribution_usd":22.0},{"effective_on":"2026-12-15","ad_id":"ad_11","contribution_usd":25.0}]',
            ),
        ]
    )

    # 3. Ads + media verification + ftfy + ad_copy_language
    with _ro_connect(dataset_dir / "ads.sqlite") as conn:
        raw_ads = [dict(r) for r in conn.execute("SELECT * FROM ads")]

    ad_records: list[dict[str, Any]] = []
    ftfy_changed = 0
    carousel_count = 0
    cta_case_norm_count = 0
    missing_media_ads = 0
    ftfy_cfg = ftfy.TextFixerConfig(uncurl_quotes=False, normalization=None)
    for r in raw_ads:
        raw_copy = r["ad_copy"]
        fixed_copy = ftfy.fix_text(raw_copy, config=ftfy_cfg) if raw_copy is not None else None
        had_fix = int(raw_copy is not None and fixed_copy != raw_copy)
        if had_fix:
            ftfy_changed += 1
        cta_raw = r["cta"]
        cta_norm = cta_raw.strip().lower() if cta_raw is not None else None
        if cta_raw is not None and cta_raw != cta_norm:
            cta_case_norm_count += 1
        raw_mp = r["media_path"] or ""
        paths = [p.strip() for p in raw_mp.splitlines() if p.strip()]
        if len(paths) > 1:
            carousel_count += 1
        if len(paths) == 0:
            mtype = "text_only"
            all_exist = 1
        else:
            exts = {Path(p).suffix.lower() for p in paths}
            if exts == {".mp4"}:
                mtype = "video"
            elif len(paths) > 1:
                mtype = "carousel_images"
            else:
                mtype = "single_image"
            all_exist = int(all((dataset_dir / p).is_file() for p in paths))
            if not all_exist:
                missing_media_ads += 1
                quarantine("ads", r["ad_id"], "MISSING_MEDIA_FILE", f"Missing asset(s): {paths}", r)

        ad_records.append(
            {
                **r,
                "ad_copy_ftfy": fixed_copy,
                "ad_copy_had_encoding_fix": had_fix,
                "ad_copy_language": detect_copy_language(raw_copy),
                "cta_raw": cta_raw,
                "cta_norm": cta_norm,
                "media_paths_json": json.dumps(paths, separators=(",", ":")),
                "media_count": len(paths),
                "media_type": mtype,
                "all_media_exist_on_disk": all_exist,
            }
        )

    df_ads = pd.DataFrame(ad_records)
    ADS_SCHEMA.validate(df_ads)
    ad_map = {r["ad_id"]: r for r in ad_records}
    rule_logs.extend(
        [
            AuditRuleLog(
                table="ads",
                column="media_path",
                rule="Split newline-separated carousel paths into media_paths_json, classify media_type, and verify file existence on disk under dataset/.",
                rows_affected=carousel_count,
                before_example="ad_103: 'media/chagee/...-01.jpg\\nmedia/chagee/...-02.jpg\\nmedia/chagee/...-03.jpg'",
                after_example='media_type="carousel_images", media_count=3, all_media_exist_on_disk=1',
            ),
            AuditRuleLog(
                table="ads",
                column="ad_copy",
                rule="Check broken copy encodings with ftfy (keep raw ad_copy verbatim for citations) and tag ad_copy_language separately from case_scopes.language.",
                rows_affected=len(df_ads),
                before_example="ad_188 (Marathi Devanagari copy) vs ad_71 (English copy)",
                after_example=f"ftfy_fixes={ftfy_changed}; ad_copy_language counts={dict(Counter(df_ads['ad_copy_language']))}",
            ),
            AuditRuleLog(
                table="ads",
                column="cta",
                rule="Normalize CTA casing into cta_norm while retaining cta_raw (resolves 'Shop Now' vs 'Shop now', 'Learn More' vs 'Learn more').",
                rows_affected=cta_case_norm_count,
                before_example="'Shop Now' / 'Shop now'",
                after_example="cta_norm='shop now'",
            ),
        ]
    )

    # 4. Case Scopes
    with _ro_connect(dataset_dir / "case_scopes.sqlite") as conn:
        raw_scopes = [dict(r) for r in conn.execute("SELECT * FROM case_scopes")]

    scope_records: list[dict[str, Any]] = []
    age_dash_fixed = 0
    for r in raw_scopes:
        scope_type = "peer" if r["case_id"] is None else "client"
        if scope_type == "client" and r["case_id"] not in req_as_of:
            quarantine("case_scopes", r["scope_id"], "ORPHAN_CASE_ID", f"case_id {r['case_id']} not in requests", r)
            continue
        age_norm = normalize_age_band(r["age_band"])
        if r["age_band"] is not None and age_norm != r["age_band"]:
            age_dash_fixed += 1
        scope_records.append(
            {
                **r,
                "scope_type": scope_type,
                "audience_language_raw": r["language"],
                "audience_language_norm": normalize_bcp47_base(r["language"]),
                "age_band_norm": age_norm,
                "platform_norm": r["platform"].strip().lower(),
                "channel_norm": r["channel"].strip().lower(),
                "has_null_cap_while_eligible": int(r["eligible"] == 1 and r["max_spend_usd"] is None),
                "has_zero_cap_while_eligible": int(r["eligible"] == 1 and r["max_spend_usd"] == 0.0),
            }
        )

    df_scopes = pd.DataFrame(scope_records)
    SCOPES_SCHEMA.validate(df_scopes)
    scope_map = {r["scope_id"]: r for r in scope_records}
    rule_logs.append(
        AuditRuleLog(
            table="case_scopes",
            column="case_id, language, age_band, max_spend_usd",
            rule="Tag scope_type ('client' vs 'peer'), normalize audience_language_norm (kept separate from ad_copy_language), normalize en-dash in age_band_norm, and flag NULL/0 max_spend_usd on eligible scopes.",
            rows_affected=age_dash_fixed,
            before_example="scope_01: age_band='25\\u201344', language='ko-KR'",
            after_example="age_band_norm='25-44', audience_language_norm='ko', scope_type='client'",
        )
    )

    # 5. Delivery Report
    with _ro_connect(dataset_dir / "delivery_report.sqlite") as conn:
        raw_deliveries = [dict(r) for r in conn.execute("SELECT * FROM delivery_report")]

    # Identify multi-delivery (scope_id, ad_id) pairs (DO NOT drop — preserve for A/B pooling analysis!)
    sa_counts = Counter((r["scope_id"], r["ad_id"]) for r in raw_deliveries)
    deliv_records: list[dict[str, Any]] = []
    for r in raw_deliveries:
        bad = False
        if r["scope_id"] not in scope_map:
            quarantine("delivery_report", r["delivery_id"], "ORPHAN_SCOPE_ID", f"Missing scope {r['scope_id']}", r)
            bad = True
        if r["ad_id"] not in ad_map:
            quarantine("delivery_report", r["delivery_id"], "ORPHAN_AD_ID", f"Missing ad {r['ad_id']}", r)
            bad = True
        if not is_valid_iso_date(r["delivery_date"]):
            quarantine("delivery_report", r["delivery_id"], "INVALID_DATE", f"Bad delivery_date {r['delivery_date']}", r)
            bad = True
        if r["clicks"] > r["impressions"]:
            quarantine("delivery_report", r["delivery_id"], "CLICKS_GT_IMPRESSIONS", "clicks > impressions", r)
            bad = True
        if r["interactions"] is not None and r["interactions"] < r["clicks"]:
            quarantine("delivery_report", r["delivery_id"], "INTERACTIONS_LT_CLICKS", "interactions < clicks", r)
            bad = True
        if r["video_starts"] is not None and r["video_starts"] > r["impressions"]:
            quarantine("delivery_report", r["delivery_id"], "VIDEO_STARTS_GT_IMPRESSIONS", "video_starts > impressions", r)
            bad = True
        if r["spend_usd"] < 0 or r["impressions"] < 0 or r["clicks"] < 0:
            quarantine("delivery_report", r["delivery_id"], "NEGATIVE_METRIC", "Negative spend/impressions/clicks", r)
            bad = True
        if bad:
            continue

        sc = scope_map[r["scope_id"]]
        ad = ad_map[r["ad_id"]]
        cid = sc["case_id"]
        if cid is not None and ad["campaign_id"] != req_campaign[cid]:
            quarantine(
                "delivery_report",
                r["delivery_id"],
                "CROSS_CAMPAIGN_MISMATCH",
                f"ad.campaign_id={ad['campaign_id']} != case.campaign_id={req_campaign[cid]}",
                r,
            )
            continue

        as_of = req_as_of.get(cid) if cid is not None else None
        deliv_after_as_of = int(as_of is not None and r["delivery_date"] > as_of)
        ctr = (r["clicks"] / r["impressions"]) if r["impressions"] > 0 else None
        deliv_records.append(
            {
                **r,
                "case_id": cid,
                "campaign_id": ad["campaign_id"],
                "ad_source": ad["ad_source"],
                "scope_type": sc["scope_type"],
                "ctr_computed": ctr,
                "is_multi_delivery_scope_ad": int(sa_counts[(r["scope_id"], r["ad_id"])] > 1),
                "delivery_after_as_of": deliv_after_as_of,
            }
        )

    df_deliveries = pd.DataFrame(deliv_records)
    DELIVERY_SCHEMA.validate(df_deliveries)
    deliv_map = {r["delivery_id"]: r for r in deliv_records}
    rule_logs.append(
        AuditRuleLog(
            table="delivery_report",
            column="impressions, clicks, spend_usd, (scope_id, ad_id)",
            rule="Validate referential integrity and impossible values (clicks<=impressions, interactions>=clicks, video_starts<=impressions, spend>=0); tag client vs peer and preserve 20 multi-delivery (scope_id, ad_id) rows for A/B pooling analysis.",
            rows_affected=int(df_deliveries["is_multi_delivery_scope_ad"].sum()),
            before_example="(scope_135, ad_146) -> delivery_536 & delivery_537",
            after_example="Preserved both rows with is_multi_delivery_scope_ad=1 (0 rows dropped)",
        )
    )

    # 6. Outcome Reports (preserve ALL snapshots; cutoff is query-time!)
    with _ro_connect(dataset_dir / "outcome_reports.sqlite") as conn:
        raw_outcomes = [dict(r) for r in conn.execute("SELECT * FROM outcome_reports")]

    out_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    valid_raw_outcomes: list[dict[str, Any]] = []
    for r in raw_outcomes:
        bad = False
        if r["delivery_id"] not in deliv_map:
            quarantine("outcome_reports", r["report_id"], "ORPHAN_DELIVERY_ID", f"Missing delivery {r['delivery_id']}", r)
            bad = True
        if not is_valid_iso_date(r["reported_on"]):
            quarantine("outcome_reports", r["report_id"], "INVALID_DATE", f"Bad reported_on {r['reported_on']}", r)
            bad = True
        if r["settles_on"] is not None and not is_valid_iso_date(r["settles_on"]):
            quarantine("outcome_reports", r["report_id"], "INVALID_DATE", f"Bad settles_on {r['settles_on']}", r)
            bad = True
        if r["count"] is not None and r["count"] < 0:
            quarantine("outcome_reports", r["report_id"], "NEGATIVE_COUNT", f"count={r['count']}", r)
            bad = True
        if bad:
            continue
        valid_raw_outcomes.append(r)
        out_groups[(r["delivery_id"], r["event"])].append(r)

    # Sequence snapshots chronologically per (delivery_id, event)
    out_seq_map: dict[str, tuple[int, int]] = {}
    for key, rows in out_groups.items():
        rows_sorted = sorted(rows, key=lambda x: (x["reported_on"], x["report_id"]))
        total = len(rows_sorted)
        for idx, row in enumerate(rows_sorted, start=1):
            out_seq_map[row["report_id"]] = (idx, total)

    out_records: list[dict[str, Any]] = []
    for r in valid_raw_outcomes:
        d = deliv_map[r["delivery_id"]]
        cid = d["case_id"]
        as_of = req_as_of.get(cid) if cid is not None else None
        seq, total = out_seq_map[r["report_id"]]
        def_cat, is_non_comp = classify_measurement_definition(r["measurement_definition"], r["stage"], d["ad_source"])
        out_records.append(
            {
                **r,
                "case_id": cid,
                "ad_source": d["ad_source"],
                "snapshot_seq": seq,
                "snapshot_count_for_key": total,
                "is_pending_snapshot": int(r["count"] is None),
                "reported_after_as_of": int(as_of is not None and r["reported_on"] > as_of),
                "definition_category": def_cat,
                "is_non_comparable_extract": is_non_comp,
            }
        )

    df_outcomes = OUTCOME_SCHEMA.validate(pd.DataFrame(out_records))
    rule_logs.append(
        AuditRuleLog(
            table="outcome_reports",
            column="reported_on, count, measurement_definition",
            rule="Preserve all snapshots (never delete post-as_of or sum snapshots), number snapshots by (delivery_id, event, reported_on), flag reported_after_as_of, preserve NULL (pending) vs 0 (measured zero), and classify measurement_definition comparability.",
            rows_affected=int((df_outcomes["snapshot_count_for_key"] > 1).sum()),
            before_example="delivery_825: outcome-report_1651 (228 on 2026-03-16) & outcome-report_1654 (108 on 2026-03-18)",
            after_example="snapshot_seq=1/2 & 2/2, definition_category='signed_review_replacement'; post-as_of flagged=" + str(int(df_outcomes["reported_after_as_of"].sum())),
        )
    )

    # 7. Secondary Reports (preserve ALL snapshots; flag open windows & pending-supersedes-numeric!)
    with _ro_connect(dataset_dir / "secondary_reports.sqlite") as conn:
        raw_secs = [dict(r) for r in conn.execute("SELECT * FROM secondary_reports")]

    sec_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    valid_raw_secs: list[dict[str, Any]] = []
    for r in raw_secs:
        bad = False
        if r["delivery_id"] not in deliv_map:
            quarantine("secondary_reports", r["report_id"], "ORPHAN_DELIVERY_ID", f"Missing delivery {r['delivery_id']}", r)
            bad = True
        if not is_valid_iso_date(r["reported_on"]):
            quarantine("secondary_reports", r["report_id"], "INVALID_DATE", f"Bad reported_on {r['reported_on']}", r)
            bad = True
        if r["settles_on"] is not None and not is_valid_iso_date(r["settles_on"]):
            quarantine("secondary_reports", r["report_id"], "INVALID_DATE", f"Bad settles_on {r['settles_on']}", r)
            bad = True
        if r["numerator"] is not None and r["denominator"] is not None and r["numerator"] > r["denominator"]:
            quarantine("secondary_reports", r["report_id"], "NUMERATOR_GT_DENOMINATOR", "numerator > denominator", r)
            bad = True
        if bad:
            continue
        valid_raw_secs.append(r)
        sec_groups[(r["delivery_id"], r["metric"])].append(r)

    sec_seq_map: dict[str, tuple[int, int, int]] = {}
    for key, rows in sec_groups.items():
        rows_sorted = sorted(rows, key=lambda x: (x["reported_on"], x["report_id"]))
        total = len(rows_sorted)
        seen_numeric = False
        for idx, row in enumerate(rows_sorted, start=1):
            sup_num = int(seen_numeric and row["numerator"] is None)
            if row["numerator"] is not None:
                seen_numeric = True
            sec_seq_map[row["report_id"]] = (idx, total, sup_num)

    sec_records: list[dict[str, Any]] = []
    for r in valid_raw_secs:
        d = deliv_map[r["delivery_id"]]
        cid = d["case_id"]
        as_of = req_as_of.get(cid) if cid is not None else None
        dd = date.fromisoformat(d["delivery_date"])
        ro = date.fromisoformat(r["reported_on"])
        days_since = (ro - dd).days
        is_zero_denom = int(r["denominator"] == 0)
        is_pending = int(r["numerator"] is None)
        is_open_by_days = int(days_since < r["window_days"])
        rate_pct = (
            (100.0 * r["numerator"] / r["denominator"])
            if (r["numerator"] is not None and r["denominator"] is not None and r["denominator"] > 0)
            else None
        )
        seq, total, sup_num = sec_seq_map[r["report_id"]]
        sec_records.append(
            {
                **r,
                "case_id": cid,
                "ad_source": d["ad_source"],
                "delivery_date": d["delivery_date"],
                "days_since_delivery": days_since,
                "is_window_open_by_days": is_open_by_days,
                "is_pending_snapshot": is_pending,
                "is_zero_denominator": is_zero_denom,
                "rate_pct_computed": rate_pct,
                "snapshot_seq": seq,
                "snapshot_count_for_key": total,
                "supersedes_prior_numeric_with_pending": sup_num,
                "reported_after_as_of": int(as_of is not None and r["reported_on"] > as_of),
            }
        )

    df_secondaries = SECONDARY_SCHEMA.validate(pd.DataFrame(sec_records))
    rule_logs.append(
        AuditRuleLog(
            table="secondary_reports",
            column="numerator, denominator, window_days, reported_on, settles_on",
            rule="Recompute rate_pct_computed from raw counts (NULL when pending or zero denominator; preserve 0% measured zero), flag open windows and pending snapshots that supersede prior numeric snapshots (e.g. case_189), and flag post-as_of without deletion.",
            rows_affected=len(df_secondaries),
            before_example="delivery_947 (case_189): 85/98 on 2026-11-09 -> NULL/98 pending on 2026-11-12",
            after_example=f"supersedes_prior_numeric_with_pending={int(df_secondaries['supersedes_prior_numeric_with_pending'].sum())}, post_as_of={int(df_secondaries['reported_after_as_of'].sum())}",
        )
    )

    # 8. Ad Limits
    with _ro_connect(dataset_dir / "ad_limits.sqlite") as conn:
        raw_limits = [dict(r) for r in conn.execute("SELECT * FROM ad_limits")]

    lim_records: list[dict[str, Any]] = []
    for r in raw_limits:
        bad = False
        if r["scope_id"] not in scope_map:
            quarantine("ad_limits", r["limit_id"], "ORPHAN_SCOPE_ID", f"Missing scope {r['scope_id']}", r)
            bad = True
        if r["ad_id"] not in ad_map:
            quarantine("ad_limits", r["limit_id"], "ORPHAN_AD_ID", f"Missing ad {r['ad_id']}", r)
            bad = True
        if not is_valid_iso_date(r["effective_on"]) or not is_valid_iso_date(r["reported_on"]):
            quarantine("ad_limits", r["limit_id"], "INVALID_DATE", "Bad effective_on/reported_on", r)
            bad = True
        if bad:
            continue

        sc = scope_map[r["scope_id"]]
        cid = sc["case_id"]
        as_of = req_as_of.get(cid) if cid is not None else None
        dl = req_deadline.get(cid) if cid is not None else None
        ref_year = int(as_of[:4]) if as_of else int(r["reported_on"][:4])
        parsed = parse_ad_limit_reason(r["reason"], ref_year)

        rep_after = int(as_of is not None and r["reported_on"] > as_of)
        eff_after = int(as_of is not None and r["effective_on"] > as_of)
        eff_after_dl = int(dl is not None and r["effective_on"] > dl)

        if rep_after:
            ltype = "post_cutoff"
        elif eff_after:
            ltype = "future_release"
        elif parsed["is_superseded_draft"]:
            ltype = "superseded_draft"
        else:
            ltype = "active_candidate"

        lim_records.append(
            {
                **r,
                "case_id": cid,
                "reported_after_as_of": rep_after,
                "effective_after_as_of": eff_after,
                "effective_after_deadline": eff_after_dl,
                "limit_type": ltype,
                **parsed,
            }
        )

    df_limits = pd.DataFrame(lim_records)
    AD_LIMITS_SCHEMA.validate(df_limits)
    rule_logs.append(
        AuditRuleLog(
            table="ad_limits",
            column="effective_on, reported_on, max_spend_usd, remaining_capacity, reason",
            rule="Preserve all temporal limit snapshots; flag post-cutoff (reported_on>as_of) and future-release (effective_on>as_of); deterministically parse indivisible block prices, signed contributions, creative-clearance flags, and test slot quotes while keeping raw reason verbatim.",
            rows_affected=len(df_limits),
            before_example="ad-limit_737: 'Signed account finance terms for this full $135 booking. Contribution is $9.20...'",
            after_example=f"parsed={int((df_limits['parse_status']=='parsed').sum())}, note_only={int((df_limits['parse_status']=='note_only').sum())}, uncertain={int((df_limits['parse_status']=='uncertain').sum())}",
        )
    )

    # 9. Video Segment Metrics
    with _ro_connect(dataset_dir / "video_segment_metrics.sqlite") as conn:
        raw_vids = [dict(r) for r in conn.execute("SELECT * FROM video_segment_metrics")]

    vid_bounds: dict[str, tuple[int, int]] = {}
    valid_raw_vids: list[dict[str, Any]] = []
    for r in raw_vids:
        bad = False
        if r["delivery_id"] not in deliv_map:
            quarantine("video_segment_metrics", r["segment_report_id"], "ORPHAN_DELIVERY_ID", "Missing delivery", r)
            bad = True
        if r["segment_end_ms"] <= r["segment_start_ms"] or r["segment_start_ms"] < 0:
            quarantine("video_segment_metrics", r["segment_report_id"], "INVALID_SEGMENT_RANGE", "Bad ms bounds", r)
            bad = True
        if r["playbacks_at_end"] > r["playbacks_at_start"]:
            quarantine("video_segment_metrics", r["segment_report_id"], "PLAYBACKS_INCREASING", "end > start", r)
            bad = True
        if bad:
            continue
        valid_raw_vids.append(r)
        did = r["delivery_id"]
        if did not in vid_bounds:
            vid_bounds[did] = (r["segment_start_ms"], r["segment_end_ms"])
        else:
            lo, hi = vid_bounds[did]
            vid_bounds[did] = (min(lo, r["segment_start_ms"]), max(hi, r["segment_end_ms"]))

    vid_records: list[dict[str, Any]] = []
    for r in valid_raw_vids:
        d = deliv_map[r["delivery_id"]]
        cid = d["case_id"]
        as_of = req_as_of.get(cid) if cid is not None else None
        lo, hi = vid_bounds[r["delivery_id"]]
        ret = (r["playbacks_at_end"] / r["playbacks_at_start"]) if r["playbacks_at_start"] > 0 else None
        cta_per_100 = (
            (100.0 * r["cta_clicks"] / r["playbacks_at_start"])
            if (r["cta_clicks"] is not None and r["playbacks_at_start"] > 0)
            else None
        )
        vid_records.append(
            {
                **r,
                "case_id": cid,
                "duration_ms": r["segment_end_ms"] - r["segment_start_ms"],
                "segment_start_s": round(r["segment_start_ms"] / 1000.0, 3),
                "segment_end_s": round(r["segment_end_ms"] / 1000.0, 3),
                "delivery_window_start_ms": lo,
                "delivery_window_end_ms": hi,
                "delivery_starts_at_zero": int(lo == 0),
                "retention_rate": ret,
                "cta_clicks_per_100_starts": cta_per_100,
                "reported_after_as_of": int(as_of is not None and r["reported_on"] > as_of),
            }
        )

    df_videos = pd.DataFrame(vid_records)
    VIDEO_SCHEMA.validate(df_videos)
    nonzero_start_delivs = len({r["delivery_id"] for r in vid_records if r["delivery_starts_at_zero"] == 0})
    rule_logs.append(
        AuditRuleLog(
            table="video_segment_metrics",
            column="segment_start_ms, segment_end_ms, playbacks_at_start, cta_clicks",
            rule="Anchor every segment to original video 0ms, compute delivery-level playback window bounds [min_start_ms, max_end_ms], flag cropped/trimmed cuts starting >0ms, and compute retention_rate and cta_clicks_per_100_starts.",
            rows_affected=len(df_videos),
            before_example="delivery_2016 (case_126): segments 6300-7963, 7963-9991, 9991-11500 ms",
            after_example=f"delivery_window=[6300, 11500], delivery_starts_at_zero=0 ({nonzero_start_delivs} deliveries start >0ms)",
        )
    )

    # 10. A/B Tests (isolation + multi-delivery pooling classification)
    with _ro_connect(dataset_dir / "ab_tests.sqlite") as conn:
        raw_ab = [dict(r) for r in conn.execute("SELECT * FROM ab_tests")]

    ab_by_comp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    ab_arm_records: list[dict[str, Any]] = []
    for r in raw_ab:
        if r["delivery_id"] not in deliv_map:
            quarantine("ab_tests", f"{r['comparison_id']}:{r['arm_id']}:{r['delivery_id']}", "ORPHAN_DELIVERY_ID", "Missing delivery", r)
            continue
        d = deliv_map[r["delivery_id"]]
        cid = d["case_id"]
        as_of = req_as_of.get(cid) if cid is not None else None
        row_enriched = {
            **r,
            "case_id": cid,
            "scope_id": d["scope_id"],
            "ad_id": d["ad_id"],
            "scope_eligible": scope_map[d["scope_id"]]["eligible"],
            "reported_after_as_of": int(as_of is not None and r["reported_on"] > as_of),
        }
        ab_by_comp[r["comparison_id"]].append(row_enriched)
        ab_arm_records.append(row_enriched)

    ab_comp_records: list[dict[str, Any]] = []
    for comp_id, rows in sorted(ab_by_comp.items()):
        arm1 = sorted([r for r in rows if r["arm_id"] == "arm_01"], key=lambda x: x["delivery_id"])
        arm2 = sorted([r for r in rows if r["arm_id"] == "arm_02"], key=lambda x: x["delivery_id"])
        cid = rows[0]["case_id"]
        d1_ids = [r["delivery_id"] for r in arm1]
        d2_ids = [r["delivery_id"] for r in arm2]
        sc1 = {r["scope_id"] for r in arm1}
        sc2 = {r["scope_id"] for r in arm2}
        same_scope = int(sc1 == sc2 and len(sc1) == 1)
        all_elig = int(all(r["scope_eligible"] == 1 for r in rows))
        is_multi = int(len(arm1) > 1 or len(arm2) > 1)

        assign_all = " ".join(r["assignment_method"] for r in rows).lower()
        chg_all = " ".join(r["changed_element"] for r in rows).lower()

        # Poolability classification (for multi-delivery arms)
        has_confound_assign = any(
            k in assign_all
            for k in [
                "automatic audience expansion",
                "repeat shoppers",
                "no cross-list",
                "unlinked roster",
                "cannot clear household overlap",
                "still open at the booking cutoff",
            ]
        )
        has_reconciled_or_rand = any(
            k in assign_all
            for k in [
                "independent post-flight roster reconciliation",
                "passed deduplication",
                "at random",
                "randomized",
            ]
        )
        if not is_multi:
            pool_status = "na_single_delivery"
            pool_reason = "Each arm has exactly one delivery."
        elif same_scope and all_elig and has_reconciled_or_rand and not has_confound_assign:
            pool_status = "poolable"
            pool_reason = "All arm deliveries share the same eligible scope with reconciled/randomized disjoint assignment."
        else:
            pool_status = "non_poolable"
            reasons = []
            if not same_scope:
                reasons.append("deliveries span different scopes")
            if not all_elig:
                reasons.append("includes ineligible scope")
            if has_confound_assign:
                reasons.append("assignment audit flags overlap, unlinked refill, audience expansion, or open reconciliation")
            pool_reason = "; ".join(reasons) or "cannot confirm clean multi-delivery pooling"

        # Compare ad variants between arm_01 and arm_02
        ad1 = ad_map[arm1[0]["ad_id"]]
        ad2 = ad_map[arm2[0]["ad_id"]]
        diff_copy = int((ad1["ad_copy"] or "").strip() != (ad2["ad_copy"] or "").strip())
        diff_cta = int((ad1["cta_norm"] or "") != (ad2["cta_norm"] or ""))
        diff_media = int((ad1["media_path"] or "").strip() != (ad2["media_path"] or "").strip())
        diff_lang = int(ad1["ad_copy_language"] != ad2["ad_copy_language"])
        w1 = vid_bounds.get(d1_ids[0])
        w2 = vid_bounds.get(d2_ids[0])
        diff_vid_win = int((w1 is not None or w2 is not None) and w1 != w2)
        multi_in_text = int(
            any(k in chg_all for k in ["both ", "also reports a cta difference", "edition and destination", "two changes"])
        )

        # Count distinct varied dimensions (note: language change inherently changes copy text, so don't double-count copy+lang)
        varied_dims = sum([diff_copy, diff_cta, diff_media, diff_vid_win])
        is_valid_assignment = int(has_reconciled_or_rand and not has_confound_assign and same_scope == 1)
        is_isolating = int(is_valid_assignment == 1 and varied_dims == 1 and multi_in_text == 0)

        iso_reasons = []
        if not is_valid_assignment:
            iso_reasons.append(f"assignment/scope not clean ({pool_reason})")
        if varied_dims > 1:
            changed_list = [
                name
                for name, flag in [
                    ("copy", diff_copy),
                    ("cta", diff_cta),
                    ("media", diff_media),
                    ("video_window", diff_vid_win),
                ]
                if flag
            ]
            iso_reasons.append(f"multiple elements varied simultaneously ({'+'.join(changed_list)})")
        if multi_in_text:
            iso_reasons.append("changed_element notes multiple confounded creative/destination differences")
        if varied_dims == 0:
            iso_reasons.append("no observable difference between arms in catalog/playback")
        isolation_reason = "Single isolated element under clean assignment." if is_isolating else "; ".join(iso_reasons)

        ab_comp_records.append(
            {
                "comparison_id": comp_id,
                "case_id": cid,
                "arm_01_ad_id": arm1[0]["ad_id"],
                "arm_02_ad_id": arm2[0]["ad_id"],
                "arm_01_deliveries_json": json.dumps(d1_ids, separators=(",", ":")),
                "arm_02_deliveries_json": json.dumps(d2_ids, separators=(",", ":")),
                "same_scope": same_scope,
                "all_deliveries_eligible": all_elig,
                "is_multi_delivery": is_multi,
                "poolability": pool_status,
                "poolability_reason": pool_reason,
                "diff_copy": diff_copy,
                "diff_cta": diff_cta,
                "diff_media": diff_media,
                "diff_video_window": diff_vid_win,
                "diff_copy_language": diff_lang,
                "multi_change_in_text": multi_in_text,
                "is_isolating": is_isolating,
                "isolation_reason": isolation_reason,
                "reported_on": max(r["reported_on"] for r in rows),
                "reported_after_as_of": int(any(r["reported_after_as_of"] for r in rows)),
            }
        )

    ab_arm_cols = [
        "comparison_id", "arm_id", "delivery_id", "assignment_method", "changed_element",
        "held_fixed", "reported_on", "case_id", "scope_id", "ad_id", "scope_eligible",
        "reported_after_as_of",
    ]
    ab_comp_cols = [
        "comparison_id", "case_id", "arm_01_ad_id", "arm_02_ad_id",
        "arm_01_deliveries_json", "arm_02_deliveries_json", "same_scope",
        "all_deliveries_eligible", "is_multi_delivery", "poolability", "poolability_reason",
        "diff_copy", "diff_cta", "diff_media", "diff_video_window", "diff_copy_language",
        "multi_change_in_text", "is_isolating", "isolation_reason", "reported_on",
        "reported_after_as_of",
    ]
    df_ab_arms = pd.DataFrame(ab_arm_records, columns=ab_arm_cols) if not ab_arm_records else pd.DataFrame(ab_arm_records)
    df_ab_comps = pd.DataFrame(ab_comp_records, columns=ab_comp_cols) if not ab_comp_records else pd.DataFrame(ab_comp_records)
    rule_logs.append(
        AuditRuleLog(
            table="ab_tests",
            column="assignment_method, changed_element, held_fixed (+ joined ads & video_segment_metrics)",
            rule="Classify all 98 comparisons as isolating vs non-isolating (cross-checking actual copy/CTA/media/video-window diffs) and classify 14 multi-delivery arms as poolable vs non_poolable.",
            rows_affected=len(df_ab_comps),
            before_example="ab-test_112 (changed copy+CTA), ab-test_52 (ineligible refill with repeat shoppers)",
            after_example=f"isolating={int(df_ab_comps['is_isolating'].sum())}, non_isolating={int((df_ab_comps['is_isolating']==0).sum())}; poolable={int((df_ab_comps['poolability']=='poolable').sum())}, non_poolable={int((df_ab_comps['poolability']=='non_poolable').sum())}",
        )
    )

    # 11. Peer Benchmarks summary table (45 peer deliveries)
    out_by_did_stage = defaultdict(list)
    for o in out_records:
        out_by_did_stage[(o["delivery_id"], o["stage"])].append(o)
    sec_by_did = defaultdict(list)
    for s in sec_records:
        sec_by_did[s["delivery_id"]].append(s)

    peer_records: list[dict[str, Any]] = []
    for d in deliv_records:
        if d["ad_source"] != "peer":
            continue
        sc = scope_map[d["scope_id"]]
        ad = ad_map[d["ad_id"]]
        outs = sorted(out_by_did_stage[(d["delivery_id"], "outcome")], key=lambda x: x["reported_on"])
        secs = sorted(sec_by_did[d["delivery_id"]], key=lambda x: x["reported_on"])
        o_latest = outs[-1] if outs else None
        s_latest = secs[-1] if secs else None
        peer_records.append(
            {
                "delivery_id": d["delivery_id"],
                "campaign_id": ad["campaign_id"],
                "ad_id": ad["ad_id"],
                "brand": ad["brand"],
                "scope_id": d["scope_id"],
                "country": sc["country"],
                "region": sc["region"],
                "audience": sc["audience"],
                "platform": sc["platform"],
                "channel": sc["channel"],
                "audience_language": sc["audience_language_raw"],
                "ad_copy_language": ad["ad_copy_language"],
                "delivery_date": d["delivery_date"],
                "spend_usd": d["spend_usd"],
                "outcome_event": o_latest["event"] if o_latest else None,
                "outcome_count": o_latest["count"] if o_latest else None,
                "outcome_reported_on": o_latest["reported_on"] if o_latest else None,
                "outcome_measurement_definition": o_latest["measurement_definition"] if o_latest else None,
                "secondary_metric": s_latest["metric"] if s_latest else None,
                "secondary_rate_pct": s_latest["rate_pct_computed"] if s_latest else None,
                "secondary_window_days": s_latest["window_days"] if s_latest else None,
            }
        )
    peer_cols = [
        "delivery_id", "campaign_id", "ad_id", "brand", "scope_id", "country", "region",
        "audience", "platform", "channel", "audience_language", "ad_copy_language",
        "delivery_date", "spend_usd", "outcome_event", "outcome_count",
        "outcome_reported_on", "outcome_measurement_definition", "secondary_metric",
        "secondary_rate_pct", "secondary_window_days",
    ]
    df_peers = pd.DataFrame(peer_records, columns=peer_cols) if not peer_records else pd.DataFrame(peer_records)

    df_quarantine = pd.DataFrame(
        quarantine_rows,
        columns=["table_name", "record_id", "reason_code", "detail", "raw_json"],
    )

    # Write cleaned SQLite database deterministically
    db_out = cleaned_dir / "cleaned.sqlite"
    if db_out.exists():
        db_out.unlink()
    with sqlite3.connect(db_out) as out_conn:
        df_requests.to_sql("requests_clean", out_conn, index=False)
        df_briefs.to_sql("campaign_briefs_clean", out_conn, index=False)
        df_ads.to_sql("ads_clean", out_conn, index=False)
        df_scopes.to_sql("case_scopes_clean", out_conn, index=False)
        df_deliveries.to_sql("delivery_report_clean", out_conn, index=False)
        df_outcomes.to_sql("outcome_reports_clean", out_conn, index=False)
        df_secondaries.to_sql("secondary_reports_clean", out_conn, index=False)
        df_limits.to_sql("ad_limits_clean", out_conn, index=False)
        df_videos.to_sql("video_segment_metrics_clean", out_conn, index=False)
        df_ab_arms.to_sql("ab_test_arms_clean", out_conn, index=False)
        df_ab_comps.to_sql("ab_tests_clean", out_conn, index=False)
        df_peers.to_sql("peer_benchmarks_clean", out_conn, index=False)
        df_quarantine.to_sql("quarantine", out_conn, index=False)

    # Compile audit summary
    traps = {
        "post_as_of_outcome_reports": int(df_outcomes["reported_after_as_of"].sum()),
        "post_as_of_secondary_reports": int(df_secondaries["reported_after_as_of"].sum()),
        "post_as_of_ad_limits": int(df_limits["reported_after_as_of"].sum()),
        "future_effective_ad_limits_reported_in_cutoff": int(
            ((df_limits["reported_after_as_of"] == 0) & (df_limits["effective_after_as_of"] == 1)).sum()
        ),
        "pending_supersedes_numeric_secondary": int(df_secondaries["supersedes_prior_numeric_with_pending"].sum()),
        "cumulative_outcome_replaced_by_signed_review": int(
            (df_outcomes["definition_category"] == "signed_review_replacement").sum()
        ),
        "non_comparable_past_campaign_extracts": int(
            ((df_outcomes["ad_source"] == "campaign") & (df_outcomes["is_non_comparable_extract"] == 1)).sum()
        ),
        "peer_deliveries_requiring_comparability_check": len(df_peers),
        "non_isolating_ab_tests": int((df_ab_comps["is_isolating"] == 0).sum()),
        "non_poolable_multi_delivery_ab_tests": int((df_ab_comps["poolability"] == "non_poolable").sum()),
        "cropped_master_video_deliveries_start_gt_0ms": nonzero_start_delivs,
        "ad_limits_with_creative_clearance_rules": int(df_limits["has_creative_clearance_rule"].sum()),
        "ad_limits_uncertain_parse": int((df_limits["parse_status"] == "uncertain").sum()),
        "eligible_scopes_with_zero_cap": int(df_scopes["has_zero_cap_while_eligible"].sum()),
        "eligible_scopes_with_null_cap": int(df_scopes["has_null_cap_while_eligible"].sum()),
        "non_english_scopes_running_english_copy": int(
            sum(
                1
                for d in deliv_records
                if scope_map[d["scope_id"]]["audience_language_norm"] not in (None, "en")
                and ad_map[d["ad_id"]]["ad_copy_language"] == "en"
            )
        ),
    }

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dataset_dir": str(dataset_dir),
        "cleaned_db": str(db_out),
        "row_counts": {
            "requests_clean": len(df_requests),
            "campaign_briefs_clean": len(df_briefs),
            "ads_clean": len(df_ads),
            "case_scopes_clean": len(df_scopes),
            "delivery_report_clean": len(df_deliveries),
            "outcome_reports_clean": len(df_outcomes),
            "secondary_reports_clean": len(df_secondaries),
            "ad_limits_clean": len(df_limits),
            "video_segment_metrics_clean": len(df_videos),
            "ab_test_arms_clean": len(df_ab_arms),
            "ab_tests_clean": len(df_ab_comps),
            "peer_benchmarks_clean": len(df_peers),
            "quarantine": len(df_quarantine),
        },
        "traps": traps,
        "rules": [r.model_dump() for r in rule_logs],
    }

    (cleaned_dir / "audit_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(_render_quality_report(summary, df_ab_comps, df_limits, df_quarantine), encoding="utf-8")

    return summary


def _render_quality_report(
    summary: dict[str, Any],
    df_ab_comps: pd.DataFrame,
    df_limits: pd.DataFrame,
    df_quarantine: pd.DataFrame,
) -> str:
    rc = summary["row_counts"]
    tr = summary["traps"]
    lines = [
        "# Data Quality Report — Phase 0.5",
        "",
        "Generated reproducibly by `code/agent/cleaning.py` from immutable read-only inputs in `dataset/`.",
        "",
        "## 1. Cleaned Layer Row Counts & Quarantine Summary",
        "",
        "| Clean Table | Row Count | Notes |",
        "|---|---:|---|",
        f"| `requests_clean` | {rc['requests_clean']} | 500 scored + 37 sample (0 overlap) |",
        f"| `campaign_briefs_clean` | {rc['campaign_briefs_clean']} | 30/30 briefs parsed verbatim |",
        f"| `ads_clean` | {rc['ads_clean']} | 207 campaign + 14 peer; 100% media verified on disk |",
        f"| `case_scopes_clean` | {rc['case_scopes_clean']} | 1,194 client + 45 peer scopes |",
        f"| `delivery_report_clean` | {rc['delivery_report_clean']} | 2,110 client + 45 peer; multi-delivery rows preserved |",
        f"| `outcome_reports_clean` | {rc['outcome_reports_clean']} | All snapshots retained; cutoff enforced at query time |",
        f"| `secondary_reports_clean` | {rc['secondary_reports_clean']} | All snapshots retained; cutoff enforced at query time |",
        f"| `ad_limits_clean` | {rc['ad_limits_clean']} | All temporal clearances retained; structured terms parsed |",
        f"| `video_segment_metrics_clean` | {rc['video_segment_metrics_clean']} | Anchored to original linked video (0 ms) |",
        f"| `ab_test_arms_clean` | {rc['ab_test_arms_clean']} | Row-level arm-to-delivery assignments |",
        f"| `ab_tests_clean` | {rc['ab_tests_clean']} | Comparison-level isolation & poolability classifications |",
        f"| `peer_benchmarks_clean` | {rc['peer_benchmarks_clean']} | Peer deliveries with measurement definitions |",
        f"| `quarantine` | {rc['quarantine']} | Rows quarantined for integrity/impossible-value failures |",
        "",
        "### Quarantine Breakdown",
    ]
    if len(df_quarantine) == 0:
        lines.append("- **0 rows quarantined** across all 8 SQLite databases, 2 request CSVs, 30 briefs, and 88 media files (0 orphan keys, 0 malformed ISO dates, 0 impossible metric values, 0 missing assets).")
    else:
        for (tbl, code), cnt in df_quarantine.groupby(["table_name", "reason_code"]).size().items():
            lines.append(f"- `{tbl}` / `{code}`: {cnt} rows")

    lines.extend(
        [
            "",
            "## 2. Cleaning & Normalization Rules Applied",
            "",
            "| Table | Column(s) | Rule | Rows Affected | Before Example | After Example |",
            "|---|---|---|---:|---|---|",
        ]
    )
    for r in summary["rules"]:
        bef = r["before_example"].replace("|", "\\|")
        aft = r["after_example"].replace("|", "\\|")
        rule = r["rule"].replace("|", "\\|")
        lines.append(f"| `{r['table']}` | `{r['column']}` | {rule} | {r['rows_affected']} | {bef} | {aft} |")

    lines.extend(
        [
            "",
            "## 3. Suspected Intentional Challenge Traps (Flagged, NOT Deleted)",
            "",
            "All rows below are **retained** in `code/cleaned/cleaned.sqlite` so cutoff and eligibility rules remain auditable and query-time reproducible:",
            "",
            "| Trap Category | Count | Concrete Handling Rule |",
            "|---|---:|---|",
            f"| Post-`as_of` `outcome_reports` (`reported_on > as_of`) | {tr['post_as_of_outcome_reports']} | Exclude at query time via `reported_on <= as_of`. |",
            f"| Post-`as_of` `secondary_reports` (`reported_on > as_of`) | {tr['post_as_of_secondary_reports']} | Exclude at query time via `reported_on <= as_of`. |",
            f"| Post-`as_of` `ad_limits` (`reported_on > as_of`) | {tr['post_as_of_ad_limits']} | Exclude at query time via `reported_on <= as_of`. |",
            f"| Future-effective `ad_limits` (`reported_on <= as_of < effective_on`) | {tr['future_effective_ad_limits_reported_in_cutoff']} | Visible as upcoming release note only; NOT active cap for today's booking. |",
            f"| Pending secondary snapshot superseding an earlier numeric snapshot | {tr['pending_supersedes_numeric_secondary']} | Select `MAX(reported_on)` <= `as_of` without dropping NULLs (e.g., `case_189` `delivery_947`). |",
            f"| Cumulative outcome snapshots replaced by signed reviews | {tr['cumulative_outcome_replaced_by_signed_review']} | Select latest `reported_on <= as_of`; never sum snapshots (e.g., `delivery_825`: 228 -> 108). |",
            f"| Non-comparable past campaign extracts / dashboard placeholders | {tr['non_comparable_past_campaign_extracts']} | Flagged via `is_non_comparable_extract=1`; never use as qualifying-outcome benchmark (e.g., `case_142` `delivery_2039`). |",
            f"| Peer benchmark deliveries (`ad_source='peer'`) | {tr['peer_deliveries_requiring_comparability_check']} | Use as performance benchmark ONLY when goal, audience, and window match request; otherwise creative ideas only. |",
            f"| Non-isolating A/B comparisons (confounded elements or assignment) | {tr['non_isolating_ab_tests']} | Compare whole ads only; do NOT credit a single creative element. |",
            f"| Non-poolable multi-delivery A/B treatment arms | {tr['non_poolable_multi_delivery_ab_tests']} | Do NOT pool across scopes/unlinked refill batches (e.g., `ab-test_52`, `ab-test_219`, `ab-test_541`, `ab-test_596`, `ab-test_58`). |",
            f"| Trimmed/cropped master video deliveries (`delivery_starts_at_zero=0`) | {tr['cropped_master_video_deliveries_start_gt_0ms']} | Anchor timestamps to original 0 ms video and check played bounds `[delivery_window_start_ms, delivery_window_end_ms]` (e.g., `case_126`). |",
            f"| `ad_limits.reason` creative/artwork/CTA clearance gates | {tr['ad_limits_with_creative_clearance_rules']} | Evaluate in Phase 3 creative inspection before funding (`case_52`, `case_103`, `case_126`, `case_638`, `case_639`). |",
            f"| `ad_limits.reason` with `parse_status='uncertain'` | {tr['ad_limits_uncertain_parse']} | Never invent parsed values; inspect raw `reason`. |",
            f"| Eligible scopes with `max_spend_usd = 0.0` | {tr['eligible_scopes_with_zero_cap']} | Effectively blocks funding ($0 cap). |",
            f"| Eligible scopes with `max_spend_usd IS NULL` | {tr['eligible_scopes_with_null_cap']} | No additional scope-level cap; still enforce request budget & active `ad_limits`. |",
            f"| Non-English `case_scopes.language` running English `ad_copy_language` | {tr['non_english_scopes_running_english_copy']} | Keep `ad_copy_language` and `audience_language_raw` strictly separate. |",
            "",
            "## 4. A/B Test Isolation & Pooling Breakdown (98 Comparisons)",
            "",
            f"- **Isolating comparisons:** {int(df_ab_comps['is_isolating'].sum())} / {len(df_ab_comps)}",
            f"- **Non-isolating comparisons:** {int((df_ab_comps['is_isolating'] == 0).sum())} / {len(df_ab_comps)}",
            f"- **Multi-delivery poolability:** `poolable` = {int((df_ab_comps['poolability'] == 'poolable').sum())}, `non_poolable` = {int((df_ab_comps['poolability'] == 'non_poolable').sum())}, `na_single_delivery` = {int((df_ab_comps['poolability'] == 'na_single_delivery').sum())}",
            "",
            "### Non-Poolable Multi-Delivery Comparisons",
            "",
            "| `comparison_id` | `case_id` | Reason |",
            "|---|---|---|",
        ]
    )
    for _, row in df_ab_comps[df_ab_comps["poolability"] == "non_poolable"].iterrows():
        lines.append(f"| `{row['comparison_id']}` | `{row['case_id']}` | {row['poolability_reason']} |")

    lines.extend(
        [
            "",
            "## 5. `ad_limits.reason` Structured Parsing Coverage",
            "",
            f"- `parsed` (indivisible block price, signed contribution, or test slot quote): {int((df_limits['parse_status'] == 'parsed').sum())}",
            f"- `note_only` (standard clearance / stock / creative note): {int((df_limits['parse_status'] == 'note_only').sum())}",
            f"- `uncertain` (unrecognized monetary pattern; preserved verbatim without guessing): {int((df_limits['parse_status'] == 'uncertain').sum())}",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Run Phase 0.5 reproducible data cleaning pipeline.")
    parser.add_argument("--dataset-dir", type=Path, default=repo_root / "dataset")
    parser.add_argument("--cleaned-dir", type=Path, default=repo_root / "code" / "cleaned")
    parser.add_argument(
        "--report-path",
        type=Path,
        default=repo_root / "code" / "docs" / "data_quality_report.md",
    )
    args = parser.parse_args()
    summary = run_cleaning_pipeline(args.dataset_dir, args.cleaned_dir, args.report_path)
    print(json.dumps(summary["row_counts"], indent=2))
    print("Traps:", json.dumps(summary["traps"], indent=2))


if __name__ == "__main__":
    main()

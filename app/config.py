"""Configuration, detection rules, and workflow constants for AEGIS X.

All thresholds are configurable starting values for the hackathon prototype,
not validated department policy.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "aegis_x.db"

APP_NAME = "Missed Ration AEGIS X"
APP_TAGLINE = "Detect the gap. Understand the barrier. Restore access."
APP_THEME = "Consumer Affairs, Food & Civil Supplies"

# Fixed 6-month synthetic reporting window ending December 2026
MONTHS = [
    "2026-07",
    "2026-08",
    "2026-09",
    "2026-10",
    "2026-11",
    "2026-12",
]

MONTH_LABELS = {
    "2026-07": "Jul 2026",
    "2026-08": "Aug 2026",
    "2026-09": "Sep 2026",
    "2026-10": "Oct 2026",
    "2026-11": "Nov 2026",
    "2026-12": "Dec 2026",
}

# Strict linear case workflow — stages cannot be skipped
CASE_STAGES = [
    "DETECTED",
    "PENDING REVIEW",
    "ASSIGNED",
    "BENEFICIARY CONTACTED",
    "ASSISTANCE INITIATED",
    "RESOLUTION VERIFIED",
]

DISTRICTS = [
    "Visakhapatnam",
    "Vijayawada (NTR)",
    "Guntur",
    "Tirupati",
    "Kurnool",
    "Nellore",
    "Kakinada",
    "Anantapur",
    "Rajahmundry (East Godavari)",
    "Kadapa",
]

LANGUAGES = {
    "te": "Telugu",
    "hi": "Hindi",
    "en": "English",
}

AGENT_CHAIN = [
    (1, "Sentinel", "Six months of transactions", "Trailing months without collection"),
    (2, "Oracle", "Gap and earlier history", "Flag or no flag, with explanation"),
    (3, "Investigator", "Authentication and data-quality evidence", "Possible reason, evidence, missing information"),
    (4, "Priority", "Duration, evidence, accessibility", "Review urgency"),
    (5, "Samvad", "Finding and preferred language", "Draft message"),
    (6, "Rescue", "Flagged finding", "Case in DETECTED state"),
    (7, "Insight", "All open alerts", "Repeated problems by district"),
]

# Demo accounts (not real authentication)
DEMO_USERS = {
    "admin": {
        "role": "administrator",
        "name": "Ananya Rao",
        "title": "District Supply Administrator",
        "household_id": None,
    },
    "officer": {
        "role": "officer",
        "name": "Ramesh Kumar",
        "title": "Food Supply Officer",
        "household_id": None,
    },
    "beneficiary_mr1008": {
        "role": "beneficiary",
        "name": "Lakshmi Devi",
        "title": "Beneficiary (MR1008 · Visakhapatnam · Telugu)",
        "household_id": "MR1008",
    },
    "beneficiary_mr1003": {
        "role": "beneficiary",
        "name": "Subbaiah Naidu",
        "title": "Beneficiary (MR1003 · Guntur · Hindi)",
        "household_id": "MR1003",
    },
    "beneficiary_mr1012": {
        "role": "beneficiary",
        "name": "Padma Reddy",
        "title": "Beneficiary (MR1012 · Tirupati · English)",
        "household_id": "MR1012",
    },
}


@dataclass(frozen=True)
class DetectionRules:
    """Configurable rule thresholds — starting values, not validated policy."""

    min_consecutive_missed_months: int = 2
    min_earlier_collection_rate: float = 0.75
    min_auth_failures_for_biometric: int = 2
    critical_missed_months: int = 3
    score_base: int = 30
    score_per_missed_month: int = 10
    score_biometric_bonus: int = 25
    score_regular_history_bonus: int = 10
    score_cap: int = 90
    disclaimer: str = (
        "Thresholds are configurable starting values, not validated department policy. "
        "Evidence score is not a probability."
    )

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_RULES = DetectionRules()

"""Deterministic synthetic dataset generator for 200 Andhra Pradesh households.

All names, IDs, shop codes, and transactions are 100% synthetic.
MR1008 is the exact PRD judge demo scenario:
  Lakshmi Devi (fictional), MR1008, Visakhapatnam, Telugu:
  regular collection (4 months), then 2 missed months with repeated biometric failures.
  Expected: Flagged, High priority, Evidence score 85.
"""
from __future__ import annotations

import random
import sqlite3

from app.config import DISTRICTS, MONTHS
from app.database import log_audit, utc_now_iso

MANDALS_BY_DISTRICT = {
    "Visakhapatnam": ["Gajuwaka", "Bheemunipatnam", "Pendurthi", "Anakapalle"],
    "Vijayawada (NTR)": ["Vijayawada Central", "Mylavaram", "Nandigama", "Jaggayyapeta"],
    "Guntur": ["Tenali", "Mangalagiri", "Ponnur", "Sattenapalli"],
    "Tirupati": ["Chandragiri", "Srikalahasti", "Gudur", "Sullurpeta"],
    "Kurnool": ["Adoni", "Nandyal", "Yemmiganur", "Dhone"],
    "Nellore": ["Kavali", "Atmakur", "Kovur", "Naidupeta"],
    "Kakinada": ["Pithapuram", "Peddapuram", "Tuni", "Ramachandrapuram"],
    "Anantapur": ["Dharmavaram", "Hindupur", "Tadipatri", "Guntakal"],
    "Rajahmundry (East Godavari)": ["Rajahmundry Rural", "Kovvur", "Nidadavole", "Mandapeta"],
    "Kadapa": ["Proddatur", "Jammalamadugu", "Pulivendula", "Badvel"],
}

SHOP_PREFIX = {
    "Visakhapatnam": "VSP",
    "Vijayawada (NTR)": "VJA",
    "Guntur": "GNT",
    "Tirupati": "TPT",
    "Kurnool": "KNL",
    "Nellore": "NLR",
    "Kakinada": "KKD",
    "Anantapur": "ATP",
    "Rajahmundry (East Godavari)": "RJY",
    "Kadapa": "KDP",
}

FIRST_NAMES = [
    "Lakshmi", "Srinivas", "Padma", "Venkata", "Rama", "Sujatha", "Subbaiah",
    "Anjali", "Prakash", "Kavitha", "Nagaraju", "Bhavani", "Mohan", "Radhika",
    "Suresh", "Sarada", "Harish", "Vasantha", "Ramesh", "Shanti", "Kiran",
    "Deepa", "Narayana", "Jyothi", "Mahesh", "Geetha", "Vijay", "Saroja",
    "Satyam", "Manjula", "Gopal", "Usha", "Prasad", "Hemalatha", "Ravi",
    "Nirmala", "Arjun", "Rekha", "Bala", "Parvathi",
]

LAST_NAMES = [
    "Devi", "Rao", "Reddy", "Naidu", "Sarma", "Kumari", "Patel", "Murthy",
    "Varma", "Shekhar", "Babu", "Chowdary", "Raju", "Prasad", "Begum",
    "Shaik", "Yadav", "Goud", "Rani", "Koteshwar",
]

CARD_TYPES = ["PHH", "AAY", "PHH", "PHH", "AAY"]


def _build_transactions(
    household_id: str,
    shop_code: str,
    scenario: str,
    rng: random.Random,
) -> list[tuple]:
    rows = []
    if scenario == "mr1008_demo":
        # 4 regular collected months + 2 missed months with repeated biometric failures
        spec = [
            ("2026-07", "collected", 0, "Collected smoothly (synthetic)"),
            ("2026-08", "collected", 0, "Collected smoothly (synthetic)"),
            ("2026-09", "collected", 0, "Collected smoothly (synthetic)"),
            ("2026-10", "collected", 0, "Collected smoothly (synthetic)"),
            ("2026-11", "missed", 2, "Two biometric authentication failures logged at ePoS (synthetic)"),
            ("2026-12", "missed", 2, "Repeated fingerprint mismatch at ePoS (synthetic)"),
        ]
    elif scenario == "critical_3missed_bio":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "missed", 1, "Biometric mismatch logged (synthetic)"),
            ("2026-11", "missed", 2, "Repeated biometric failure (synthetic)"),
            ("2026-12", "missed", 2, "Fingerprint scan timed out (synthetic)"),
        ]
    elif scenario == "critical_3missed_other":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "missed", 0, "No transaction recorded (synthetic)"),
            ("2026-11", "missed", 0, "No transaction recorded (synthetic)"),
            ("2026-12", "missed", 0, "No transaction recorded (synthetic)"),
        ]
    elif scenario == "critical_elderly_bio":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 2, "Elderly member fingerprint mismatch (synthetic)"),
            ("2026-12", "missed", 1, "Biometric retry failed (synthetic)"),
        ]
    elif scenario == "high_bio_2missed":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 1, "Fingerprint verification failed (synthetic)"),
            ("2026-12", "missed", rng.choice([1, 2]), "Biometric auth failed again (synthetic)"),
        ]
    elif scenario == "medium_epos":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 0, "ePoS terminal connectivity outage reported (synthetic)"),
            ("2026-12", "missed", 0, "ePoS offline during shop hours (synthetic)"),
        ]
    elif scenario == "medium_stock":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 0, "Local stock shortage note (synthetic)"),
            ("2026-12", "missed", 0, "Pending stock replenishment note (synthetic)"),
        ]
    elif scenario == "medium_mobility":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 0, "Long distance / mobility barrier possible (synthetic)"),
            ("2026-12", "missed", 0, "No visit recorded at assigned shop (synthetic)"),
        ]
    elif scenario == "medium_migration":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 0, "No transaction at home shop (synthetic)"),
            ("2026-12", "missed", 0, "Portability check pending (synthetic)"),
        ]
    elif scenario == "unknown_tail_mix":
        # 1 missed + 1 unknown -> MUST NOT be flagged
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 0, "No transaction recorded (synthetic)"),
            ("2026-12", "unknown", 0, "ePoS sync delayed — record unavailable (synthetic)"),
        ]
    elif scenario == "unknown_only":
        # 2 unknown months -> 0 missed, score 0, MUST NOT be flagged
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "unknown", 0, "Shop server offline — unverified (synthetic)"),
            ("2026-12", "unknown", 0, "No reliable feed received (synthetic)"),
        ]
    elif scenario == "unknown_mid_and_missed":
        # Unknown in earlier window + 2 consecutive missed -> Flagged (earlier rate over known months) & unknown listed!
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "unknown", 0, "Unverified record — excluded from missed count (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "missed", 0, "No transaction recorded (synthetic)"),
            ("2026-12", "missed", 0, "No transaction recorded (synthetic)"),
        ]
    elif scenario == "single_missed":
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "collected", 0, "Collected (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "collected", 0, "Collected (synthetic)"),
            ("2026-11", "collected", 0, "Collected (synthetic)"),
            ("2026-12", "missed", rng.choice([0, 0, 1]), "Single month missed (synthetic)"),
        ]
    elif scenario == "irregular_history":
        # Only 50% collection before the gap (<75% threshold) -> NOT flagged
        spec = [
            ("2026-07", "collected", 0, "Collected (synthetic)"),
            ("2026-08", "missed", 0, "Missed earlier (synthetic)"),
            ("2026-09", "collected", 0, "Collected (synthetic)"),
            ("2026-10", "missed", 0, "Missed earlier (synthetic)"),
            ("2026-11", "missed", 0, "No transaction recorded (synthetic)"),
            ("2026-12", "missed", 0, "No transaction recorded (synthetic)"),
        ]
    else:
        # regular healthy household
        spec = [(m, "collected", 0, "Collected smoothly (synthetic)") for m in MONTHS]

    for month, status, auth_failures, note in spec:
        rows.append((household_id, month, status, auth_failures, shop_code, note))
    return rows


def seed_database(conn: sqlite3.Connection, total: int = 200) -> dict:
    """Seed exactly 200 synthetic households in clean pre-scan state."""
    rng = random.Random(20261229)
    now = utc_now_iso()

    # Reserve deterministic showcase IDs for demo & acceptance checks
    fixed_scenarios: dict[str, dict] = {
        "MR1008": {
            "name": "Lakshmi Devi",
            "district": "Visakhapatnam",
            "mandal": "Gajuwaka",
            "shop_code": "FPS-VSP-042",
            "card_type": "PHH",
            "preferred_language": "te",
            "household_size": 4,
            "is_elderly": 0,  # Important: non-elderly so priority = HIGH, score = 85
            "accessibility_note": "Standard access",
            "scenario_tag": "mr1008_demo",
        },
        "MR1003": {
            "name": "Subbaiah Naidu",
            "district": "Guntur",
            "mandal": "Tenali",
            "shop_code": "FPS-GNT-018",
            "card_type": "AAY",
            "preferred_language": "hi",
            "household_size": 2,
            "is_elderly": 1,  # Elderly + bio failures -> CRITICAL
            "accessibility_note": "Senior citizen household (requires assisted verification)",
            "scenario_tag": "critical_elderly_bio",
        },
        "MR1012": {
            "name": "Padma Reddy",
            "district": "Tirupati",
            "mandal": "Chandragiri",
            "shop_code": "FPS-TPT-007",
            "card_type": "PHH",
            "preferred_language": "en",
            "household_size": 3,
            "is_elderly": 0,
            "accessibility_note": "Standard access",
            "scenario_tag": "critical_3missed_bio",
        },
        "MR1015": {
            "name": "Nagaraju Rao",
            "district": "Kurnool",
            "mandal": "Adoni",
            "shop_code": "FPS-KNL-031",
            "card_type": "PHH",
            "preferred_language": "te",
            "household_size": 5,
            "is_elderly": 0,
            "accessibility_note": "Standard access",
            "scenario_tag": "unknown_tail_mix",
        },
        "MR1022": {
            "name": "Kavitha Begum",
            "district": "Vijayawada (NTR)",
            "mandal": "Mylavaram",
            "shop_code": "FPS-VJA-014",
            "card_type": "PHH",
            "preferred_language": "hi",
            "household_size": 4,
            "is_elderly": 0,
            "accessibility_note": "Standard access",
            "scenario_tag": "unknown_only",
        },
        "MR1027": {
            "name": "Satyam Murthy",
            "district": "Visakhapatnam",
            "mandal": "Pendurthi",
            "shop_code": "FPS-VSP-042",
            "card_type": "AAY",
            "preferred_language": "te",
            "household_size": 3,
            "is_elderly": 1,
            "accessibility_note": "Limited mobility — shop 2.4 km away",
            "scenario_tag": "high_bio_2missed",  # Wait: elderly + bio -> Critical! Good cluster partner in Visakhapatnam
        },
        "MR1031": {
            "name": "Sujatha Kumari",
            "district": "Nellore",
            "mandal": "Kavali",
            "shop_code": "FPS-NLR-009",
            "card_type": "PHH",
            "preferred_language": "te",
            "household_size": 4,
            "is_elderly": 0,
            "accessibility_note": "Standard access",
            "scenario_tag": "single_missed",
        },
        "MR1035": {
            "name": "Mohan Yadav",
            "district": "Anantapur",
            "mandal": "Dharmavaram",
            "shop_code": "FPS-ATP-022",
            "card_type": "PHH",
            "preferred_language": "hi",
            "household_size": 4,
            "is_elderly": 0,
            "accessibility_note": "Standard access",
            "scenario_tag": "irregular_history",
        },
        "MR1040": {
            "name": "Bhavani Prasad",
            "district": "Visakhapatnam",
            "mandal": "Bheemunipatnam",
            "shop_code": "FPS-VSP-042",
            "card_type": "PHH",
            "preferred_language": "te",
            "household_size": 4,
            "is_elderly": 0,
            "accessibility_note": "Standard access",
            "scenario_tag": "unknown_mid_and_missed",
        },
    }

    # Build scenario pool for remaining 191 households
    remaining_count = total - len(fixed_scenarios)
    scenario_pool = (
        ["critical_3missed_bio"] * 4
        + ["critical_3missed_other"] * 4
        + ["critical_elderly_bio"] * 3
        + ["high_bio_2missed"] * 14
        + ["medium_epos"] * 6
        + ["medium_stock"] * 5
        + ["medium_mobility"] * 5
        + ["medium_migration"] * 5
        + ["unknown_tail_mix"] * 7
        + ["unknown_only"] * 6
        + ["unknown_mid_and_missed"] * 3
        + ["single_missed"] * 15
        + ["irregular_history"] * 9
    )
    while len(scenario_pool) < remaining_count:
        scenario_pool.append("regular")
    scenario_pool = scenario_pool[:remaining_count]
    rng.shuffle(scenario_pool)

    # Bias a few biometric issues into Visakhapatnam & Guntur so Insight shows clear clusters
    cluster_districts = [
        "Visakhapatnam",
        "Visakhapatnam",
        "Guntur",
        "Guntur",
        "Vijayawada (NTR)",
        "Tirupati",
        "Kurnool",
        "Nellore",
        "Kakinada",
        "Anantapur",
        "Rajahmundry (East Godavari)",
        "Kadapa",
    ]

    hh_rows = []
    tx_rows = []
    finding_rows = []
    pool_idx = 0

    for i in range(1, total + 1):
        hh_id = f"MR{1000 + i}"
        if hh_id in fixed_scenarios:
            meta = fixed_scenarios[hh_id]
            name = meta["name"]
            district = meta["district"]
            mandal = meta["mandal"]
            shop_code = meta["shop_code"]
            card_type = meta["card_type"]
            lang = meta["preferred_language"]
            hh_size = meta["household_size"]
            is_elderly = meta["is_elderly"]
            access_note = meta["accessibility_note"]
            scenario = meta["scenario_tag"]
        else:
            scenario = scenario_pool[pool_idx]
            pool_idx += 1
            if scenario in ("high_bio_2missed", "critical_elderly_bio"):
                district = rng.choice(cluster_districts)
            else:
                district = DISTRICTS[(i - 1) % len(DISTRICTS)]
            mandal = rng.choice(MANDALS_BY_DISTRICT[district])
            shop_num = rng.randint(1, 55)
            shop_code = f"FPS-{SHOP_PREFIX[district]}-{shop_num:03d}"
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            card_type = rng.choice(CARD_TYPES)
            lang = rng.choices(["te", "hi", "en"], weights=[0.62, 0.22, 0.16], k=1)[0]
            hh_size = rng.randint(1, 6)
            is_elderly = (
                1
                if scenario == "critical_elderly_bio"
                else (1 if (scenario == "medium_mobility" and rng.random() < 0.7) else (1 if rng.random() < 0.12 else 0))
            )
            if scenario == "medium_mobility":
                access_note = f"Limited mobility — shop {rng.uniform(1.8, 3.6):.1f} km away"
            elif is_elderly:
                access_note = "Senior citizen household"
            else:
                access_note = "Standard access"

        contact_label = f"Synthetic-Contact-{hh_id} (no real PII)"
        hh_rows.append(
            (
                hh_id,
                name,
                district,
                mandal,
                shop_code,
                card_type,
                lang,
                hh_size,
                is_elderly,
                access_note,
                contact_label,
                scenario,
                now,
            )
        )
        tx_rows.extend(_build_transactions(hh_id, shop_code, scenario, rng))
        finding_rows.append((hh_id, "pending", now))

    conn.executemany(
        """
        INSERT INTO households (
            id, name, district, mandal, shop_code, card_type, preferred_language,
            household_size, is_elderly, accessibility_note, synthetic_contact_label,
            scenario_tag, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        hh_rows,
    )
    conn.executemany(
        """
        INSERT INTO transactions (household_id, month, status, auth_failures, shop_code, note)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        tx_rows,
    )
    conn.executemany(
        """
        INSERT INTO findings (household_id, scan_status, updated_at)
        VALUES (?, ?, ?)
        """,
        finding_rows,
    )

    log_audit(
        conn,
        event_type="SYSTEM_SEEDED",
        actor_name="System",
        actor_role="system",
        summary=f"Initialized {total} synthetic households in clean pre-scan state.",
        details={"total_households": total, "demo_household": "MR1008"},
    )
    return {"total_households": total, "demo_household": "MR1008"}

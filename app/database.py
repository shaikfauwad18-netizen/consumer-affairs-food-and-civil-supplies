"""SQLite database connection, schema management, and utility helpers."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.config import DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = str(db_path or DB_PATH)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS households (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    district TEXT NOT NULL,
    mandal TEXT NOT NULL,
    shop_code TEXT NOT NULL,
    card_type TEXT NOT NULL,
    preferred_language TEXT NOT NULL CHECK (preferred_language IN ('te', 'hi', 'en')),
    household_size INTEGER NOT NULL,
    is_elderly INTEGER NOT NULL DEFAULT 0,
    accessibility_note TEXT NOT NULL DEFAULT 'Standard access',
    synthetic_contact_label TEXT NOT NULL,
    scenario_tag TEXT NOT NULL DEFAULT 'regular',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id TEXT NOT NULL,
    month TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('collected', 'missed', 'unknown')),
    auth_failures INTEGER NOT NULL DEFAULT 0,
    shop_code TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    UNIQUE(household_id, month),
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    triggered_by TEXT NOT NULL,
    total_households INTEGER NOT NULL,
    flagged_count INTEGER NOT NULL,
    cases_created INTEGER NOT NULL,
    failed_count INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL,
    insight_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS findings (
    household_id TEXT PRIMARY KEY,
    last_scan_id INTEGER,
    scan_status TEXT NOT NULL DEFAULT 'pending',
    scan_error TEXT,
    flagged INTEGER NOT NULL DEFAULT 0,
    missed_months INTEGER NOT NULL DEFAULT 0,
    earlier_collection_rate REAL NOT NULL DEFAULT 0.0,
    earlier_collected_count INTEGER NOT NULL DEFAULT 0,
    earlier_known_count INTEGER NOT NULL DEFAULT 0,
    regular_earlier_collection INTEGER NOT NULL DEFAULT 0,
    auth_failures_total INTEGER NOT NULL DEFAULT 0,
    unknown_months_json TEXT NOT NULL DEFAULT '[]',
    possible_reason TEXT NOT NULL DEFAULT 'No gap detected',
    reason_category TEXT NOT NULL DEFAULT 'none',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    missing_info_json TEXT NOT NULL DEFAULT '[]',
    score_breakdown_json TEXT NOT NULL DEFAULT '{}',
    evidence_score INTEGER NOT NULL DEFAULT 0,
    priority TEXT NOT NULL DEFAULT 'Low',
    explanation TEXT NOT NULL DEFAULT '',
    draft_te TEXT NOT NULL DEFAULT '',
    draft_hi TEXT NOT NULL DEFAULT '',
    draft_en TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE,
    FOREIGN KEY (last_scan_id) REFERENCES scans(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id TEXT NOT NULL UNIQUE,
    stage TEXT NOT NULL,
    assigned_officer TEXT,
    created_by TEXT NOT NULL,
    created_source TEXT NOT NULL DEFAULT 'agent',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS case_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    household_id TEXT NOT NULL,
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    assigned_officer TEXT,
    remark TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE,
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id TEXT NOT NULL,
    case_id INTEGER,
    language TEXT NOT NULL CHECK (language IN ('te', 'hi', 'en')),
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SIMULATED',
    approved_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE,
    FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS alert_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('valid', 'invalid', 'needs_info')),
    comment TEXT NOT NULL,
    officer_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS help_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('te', 'hi', 'en')),
    category TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SUBMITTED',
    created_at TEXT NOT NULL,
    FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    household_id TEXT,
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    step_number INTEGER NOT NULL,
    agent_name TEXT NOT NULL,
    household_id TEXT,
    status TEXT NOT NULL,
    output_json TEXT NOT NULL,
    error_message TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (scan_id) REFERENCES scans(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    name TEXT NOT NULL,
    title TEXT NOT NULL,
    household_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tx_household ON transactions(household_id);
CREATE INDEX IF NOT EXISTS idx_findings_priority ON findings(priority);
CREATE INDEX IF NOT EXISTS idx_findings_flagged ON findings(flagged);
CREATE INDEX IF NOT EXISTS idx_cases_stage ON cases(stage);
CREATE INDEX IF NOT EXISTS idx_agent_runs_scan ON agent_runs(scan_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_hh ON agent_runs(household_id);
CREATE INDEX IF NOT EXISTS idx_audit_event_type ON audit_events(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_hh ON audit_events(household_id);
"""


def init_db(db_path: Path | str | None = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


def log_audit(
    conn: sqlite3.Connection,
    *,
    event_type: str,
    actor_name: str,
    actor_role: str,
    summary: str,
    household_id: str | None = None,
    details: dict | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_events (event_type, actor_name, actor_role, household_id, summary, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_type,
            actor_name,
            actor_role,
            household_id,
            summary,
            json.dumps(details or {}, ensure_ascii=False),
            utc_now_iso(),
        ),
    )


def reset_all_tables(conn: sqlite3.Connection) -> None:
    for table in (
        "agent_runs",
        "audit_events",
        "help_requests",
        "alert_feedback",
        "messages",
        "case_events",
        "cases",
        "findings",
        "scans",
        "transactions",
        "households",
    ):
        conn.execute(f"DELETE FROM {table}")
    conn.execute("DELETE FROM sqlite_sequence")

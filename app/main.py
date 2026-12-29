"""Missed Ration AEGIS X — FastAPI Backend.

Serves the REST API and responsive single-page web interface for
Administrator, Food Supply Officer, and Beneficiary demo roles.

All data is synthetic. Demo tokens are NOT real authentication.
"""
from __future__ import annotations

import csv
import io
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agents import run_full_scan, run_insight
from app.config import (
    AGENT_CHAIN,
    APP_NAME,
    APP_TAGLINE,
    APP_THEME,
    CASE_STAGES,
    DEFAULT_RULES,
    DEMO_USERS,
    DISTRICTS,
    LANGUAGES,
    MONTH_LABELS,
)
from app.database import db_session, init_db, log_audit, reset_all_tables, utc_now_iso
from app.i18n import BENEFICIARY_UI, REASON_LABELS
from app.seed import seed_database
from app.stt import STTError, get_stt_status, transcribe_audio
from app.voice_agent import get_voice_agent_status, process_voice_turn, synthesize_speech_sarvam

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with db_session() as conn:
        count = conn.execute("SELECT COUNT(*) FROM households").fetchone()[0]
        if count == 0:
            seed_database(conn, total=200)
    yield


app = FastAPI(
    title=APP_NAME,
    description=f"{APP_TAGLINE} ({APP_THEME}) — Synthetic hackathon prototype.",
    version="1.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ── Pydantic Request Models ───────────────────────────────────────────────────
class LoginRequest(BaseModel):
    account_key: str = Field(..., description="One of DEMO_USERS keys (admin, officer, beneficiary_mr1008, etc.)")
    display_name: str | None = Field(default=None, max_length=80)


class MessageRequest(BaseModel):
    language: Literal["te", "hi", "en"]
    body: str = Field(..., min_length=5, max_length=2000)


class CaseCreateRequest(BaseModel):
    remark: str = Field(..., min_length=3, max_length=500)


class CaseAdvanceRequest(BaseModel):
    remark: str = Field(..., min_length=3, max_length=500)
    officer_name: str | None = Field(default=None, max_length=100)
    target_stage: str | None = None


class FeedbackRequest(BaseModel):
    verdict: Literal["valid", "invalid", "needs_info"]
    comment: str = Field(..., min_length=2, max_length=500)
    officer_name: str | None = Field(default=None, max_length=100)


class HelpRequestCreate(BaseModel):
    language: Literal["te", "hi", "en"]
    category: Literal["biometric", "mobility", "shop_closed", "portability", "other"]
    message: str = Field(default="", max_length=600)


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    language: Literal["te", "hi", "en"] = "en"


# ── Auth Helpers (DEMO TOKENS — NOT REAL AUTH) ────────────────────────────────
def get_current_user(
    authorization: str | None = Header(default=None),
    x_demo_token: str | None = Header(default=None),
) -> dict:
    token = x_demo_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing demo session token. Please sign in.")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE token = ?", (token,)).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Invalid or expired demo token. Please sign in again.")
    return dict(row)


def require_staff(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] not in ("administrator", "officer"):
        raise HTTPException(
            status_code=403,
            detail="Access denied. Beneficiaries can only view their own household.",
        )
    return user


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "administrator":
        raise HTTPException(
            status_code=403,
            detail="Administrator role required for this action.",
        )
    return user


def require_officer(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "officer":
        raise HTTPException(
            status_code=403,
            detail="Agent boundary: only a Food Supply Officer may approve messages, give feedback, create, assign, or advance cases.",
        )
    return user


def require_beneficiary(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "beneficiary" or not user.get("household_id"):
        raise HTTPException(
            status_code=403,
            detail="Beneficiary role required for this endpoint.",
        )
    return user


# ── Data Serialization Helpers ────────────────────────────────────────────────
def _serialize_finding(row: dict | None) -> dict | None:
    if not row:
        return None
    return {
        "scan_status": row["scan_status"],
        "scan_error": row["scan_error"],
        "last_scan_id": row["last_scan_id"],
        "flagged": bool(row["flagged"]),
        "missed_months": row["missed_months"],
        "earlier_collection_rate": row["earlier_collection_rate"],
        "earlier_collected_count": row["earlier_collected_count"],
        "earlier_known_count": row["earlier_known_count"],
        "regular_earlier_collection": bool(row["regular_earlier_collection"]),
        "auth_failures_total": row["auth_failures_total"],
        "unknown_months": json.loads(row["unknown_months_json"] or "[]"),
        "possible_reason": row["possible_reason"],
        "reason_category": row["reason_category"],
        "evidence": json.loads(row["evidence_json"] or "[]"),
        "missing_info": json.loads(row["missing_info_json"] or "[]"),
        "score_breakdown": json.loads(row["score_breakdown_json"] or "{}"),
        "evidence_score": row["evidence_score"],
        "priority": row["priority"],
        "explanation": row["explanation"],
        "drafts": {
            "te": row["draft_te"],
            "hi": row["draft_hi"],
            "en": row["draft_en"],
        },
        "updated_at": row["updated_at"],
    }


def _build_eight_stage_timeline(
    hh: dict,
    txs: list[dict],
    finding: dict | None,
    case: dict | None,
    case_events: list[dict],
    messages: list[dict],
) -> list[dict]:
    """Build the 8-stage story timeline (R10) dynamically from live DB state."""
    earlier_collected = sum(1 for t in txs[:4] if t["status"] == "collected")
    missed_txs = [t for t in txs if t["status"] == "missed"]
    auth_total = sum(int(t["auth_failures"]) for t in txs if t["status"] != "unknown")
    scanned = finding and finding["scan_status"] == "ok"
    flagged = bool(finding and finding["flagged"])
    stage = case["stage"] if case else None
    stage_idx = CASE_STAGES.index(stage) if stage in CASE_STAGES else -1

    def ev_time(target_stage: str) -> str | None:
        for ev in case_events:
            if ev["to_stage"] == target_stage:
                return ev["created_at"]
        return None

    lang_name = LANGUAGES.get(hh["preferred_language"], hh["preferred_language"])
    first_msg = messages[-1] if messages else None

    return [
        {
            "stage": 1,
            "agent": "Baseline History",
            "title": "Regular Earlier Collection",
            "detail": f"{earlier_collected}/4 earlier months collected at {hh['shop_code']}.",
            "status": "done" if earlier_collected >= 3 else "partial",
            "timestamp": txs[3]["month"] if len(txs) >= 4 else None,
        },
        {
            "stage": 2,
            "agent": "Sentinel",
            "title": "Gap Detected in Records",
            "detail": (
                f"{finding['missed_months']} consecutive missed month(s) detected."
                if scanned
                else "Awaiting AEGIS scan."
            ),
            "status": "done" if (scanned and finding["missed_months"] > 0) else ("pending" if not scanned else "skipped"),
            "timestamp": finding["updated_at"] if scanned else None,
        },
        {
            "stage": 3,
            "agent": "Oracle",
            "title": "Persistent Interruption Flagged",
            "detail": (
                finding["explanation"]
                if scanned
                else "Will evaluate gap duration and >=75% baseline rule."
            ),
            "status": "done" if flagged else ("pending" if not scanned else "info"),
            "timestamp": finding["updated_at"] if scanned else None,
        },
        {
            "stage": 4,
            "agent": "Investigator",
            "title": "Evidence & Data Gaps Logged",
            "detail": (
                f"{finding['possible_reason']} ({auth_total} auth failure(s); {len(finding['missing_info'])} gap note(s))."
                if scanned
                else "Will inspect biometric failures and missing records."
            ),
            "status": "done" if (scanned and flagged) else ("pending" if not scanned else "info"),
            "timestamp": finding["updated_at"] if scanned else None,
        },
        {
            "stage": 5,
            "agent": "Priority",
            "title": "Review Urgency & Evidence Score",
            "detail": (
                f"{finding['priority']} priority · Evidence score {finding['evidence_score']}/90 (not a probability)."
                if scanned
                else "Will assign priority and calculate score (cap 90)."
            ),
            "status": "done" if (scanned and flagged) else ("pending" if not scanned else "info"),
            "timestamp": finding["updated_at"] if scanned else None,
        },
        {
            "stage": 6,
            "agent": "Samvad",
            "title": f"{lang_name} Draft & Officer Approval",
            "detail": (
                f"Simulated {LANGUAGES.get(first_msg['language'], first_msg['language'])} message approved by {first_msg['approved_by']}."
                if first_msg
                else (
                    f"{lang_name} draft ready for officer edit & approval (simulated)."
                    if (scanned and flagged)
                    else "Awaiting scan & outreach draft."
                )
            ),
            "status": "done" if first_msg else ("ready" if (scanned and flagged) else "pending"),
            "timestamp": first_msg["created_at"] if first_msg else (finding["updated_at"] if scanned else None),
        },
        {
            "stage": 7,
            "agent": "Rescue + Officer",
            "title": "Case Opened & Officer Assigned",
            "detail": (
                f"Case #{case['id']} at stage {stage} · Officer: {case['assigned_officer'] or 'Not assigned yet'}."
                if case
                else "Awaiting Rescue agent or officer case creation."
            ),
            "status": "done" if stage_idx >= 2 else ("ready" if case else "pending"),
            "timestamp": ev_time("ASSIGNED") or (case["created_at"] if case else None),
        },
        {
            "stage": 8,
            "agent": "Officer Verification",
            "title": "Access Restored & Verified",
            "detail": (
                "Resolution verified by officer — household support complete."
                if stage == "RESOLUTION VERIFIED"
                else (
                    f"In progress (current: {stage})."
                    if stage_idx >= 3
                    else "Pending contact, assistance, and officer verification."
                )
            ),
            "status": "done" if stage == "RESOLUTION VERIFIED" else ("ready" if stage_idx >= 3 else "pending"),
            "timestamp": ev_time("RESOLUTION VERIFIED"),
        },
    ]


# ── Static & Meta Routes ──────────────────────────────────────────────────────
@app.get("/", include_in_schema=False)
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/meta")
def get_meta():
    return {
        "app_name": APP_NAME,
        "tagline": APP_TAGLINE,
        "theme": APP_THEME,
        "synthetic_only": True,
        "demo_auth_only": True,
        "case_stages": CASE_STAGES,
        "districts": DISTRICTS,
        "languages": LANGUAGES,
        "month_labels": MONTH_LABELS,
        "agent_chain": [
            {"step": s, "agent": a, "input": inp, "output": out}
            for s, a, inp, out in AGENT_CHAIN
        ],
        "rules": DEFAULT_RULES.to_dict(),
        "stt": get_stt_status(),
        "voice_agent": get_voice_agent_status(),
        "demo_accounts": [
            {"key": k, "role": v["role"], "name": v["name"], "title": v["title"], "household_id": v["household_id"]}
            for k, v in DEMO_USERS.items()
        ],
    }


@app.get("/api/config/rules")
def get_rules():
    return DEFAULT_RULES.to_dict()


# ── Authentication Routes (R1) ────────────────────────────────────────────────
@app.post("/api/auth/login")
def login(payload: LoginRequest):
    acct = DEMO_USERS.get(payload.account_key)
    if not acct:
        raise HTTPException(status_code=400, detail="Unknown demo account key.")
    display_name = (payload.display_name or "").strip() or acct["name"]
    token = secrets.token_urlsafe(24)
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO sessions (token, role, name, title, household_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (token, acct["role"], display_name, acct["title"], acct["household_id"], now),
        )
        log_audit(
            conn,
            event_type="DEMO_LOGIN",
            actor_name=display_name,
            actor_role=acct["role"],
            household_id=acct["household_id"],
            summary=f"Demo sign-in as {acct['role']} ({display_name}).",
        )
    return {
        "token": token,
        "user": {
            "role": acct["role"],
            "name": display_name,
            "title": acct["title"],
            "household_id": acct["household_id"],
        },
        "warning": "Demo tokens are not real authentication.",
    }


@app.post("/api/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    x_demo_token: str | None = Header(default=None),
):
    token = x_demo_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token:
        with db_session() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return {
        "role": user["role"],
        "name": user["name"],
        "title": user["title"],
        "household_id": user["household_id"],
    }


# ── Scan & Agent Run Routes (R3) ──────────────────────────────────────────────
@app.post("/api/scan")
def trigger_scan(user: dict = Depends(require_admin)):
    with db_session() as conn:
        result = run_full_scan(
            conn,
            triggered_by=user["name"],
            actor_role=user["role"],
            rules=DEFAULT_RULES,
        )
    return result


@app.get("/api/scans")
def list_scans(user: dict = Depends(require_staff)):
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 20").fetchall()
    return [
        {
            "id": r["id"],
            "triggered_by": r["triggered_by"],
            "total_households": r["total_households"],
            "flagged_count": r["flagged_count"],
            "cases_created": r["cases_created"],
            "failed_count": r["failed_count"],
            "duration_ms": r["duration_ms"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@app.get("/api/agent-runs")
def list_agent_runs(
    scan_id: int | None = Query(default=None),
    household_id: str | None = Query(default=None),
    agent_name: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    user: dict = Depends(require_staff),
):
    with db_session() as conn:
        if scan_id is None and not household_id:
            latest = conn.execute("SELECT id FROM scans ORDER BY id DESC LIMIT 1").fetchone()
            if latest:
                scan_id = latest["id"]

        clauses = []
        params: list = []
        if scan_id is not None:
            clauses.append("scan_id = ?")
            params.append(scan_id)
        if household_id:
            clauses.append("household_id = ?")
            params.append(household_id.strip().upper())
        if agent_name:
            clauses.append("agent_name = ?")
            params.append(agent_name)
        if status:
            clauses.append("status = ?")
            params.append(status)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = conn.execute(f"SELECT COUNT(*) FROM agent_runs {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM agent_runs {where} ORDER BY id DESC LIMIT ?",
            [*params, limit],
        ).fetchall()

    return {
        "total": total,
        "scan_id": scan_id,
        "runs": [
            {
                "id": r["id"],
                "scan_id": r["scan_id"],
                "step_number": r["step_number"],
                "agent_name": r["agent_name"],
                "household_id": r["household_id"],
                "status": r["status"],
                "output": json.loads(r["output_json"] or "{}"),
                "error_message": r["error_message"],
                "duration_ms": r["duration_ms"],
                "created_at": r["created_at"],
            }
            for r in rows
        ],
    }


# ── Dashboard (R2) ────────────────────────────────────────────────────────────
@app.get("/api/dashboard")
def get_dashboard(
    district: str | None = Query(default=None),
    user: dict = Depends(require_staff),
):
    with db_session() as conn:
        d_filter = "WHERE h.district = ?" if (district and district != "ALL") else ""
        d_params = [district] if (district and district != "ALL") else []

        total_hh = conn.execute(
            f"SELECT COUNT(*) FROM households h {d_filter}", d_params
        ).fetchone()[0]

        counts_row = conn.execute(
            f"""
            SELECT
                SUM(CASE WHEN f.flagged = 1 THEN 1 ELSE 0 END) AS flagged_count,
                SUM(CASE WHEN f.flagged = 1 AND f.priority = 'Critical' THEN 1 ELSE 0 END) AS critical_count,
                SUM(CASE WHEN f.flagged = 1 AND f.priority = 'High' THEN 1 ELSE 0 END) AS high_count,
                SUM(CASE WHEN f.flagged = 1 AND f.priority = 'Medium' THEN 1 ELSE 0 END) AS medium_count,
                SUM(CASE WHEN f.scan_status = 'scan failed' THEN 1 ELSE 0 END) AS scan_failed_count,
                SUM(CASE WHEN f.unknown_months_json != '[]' AND f.unknown_months_json IS NOT NULL THEN 1 ELSE 0 END) AS unknown_data_count,
                SUM(CASE WHEN f.scan_status = 'ok' THEN 1 ELSE 0 END) AS scanned_count
            FROM households h
            LEFT JOIN findings f ON f.household_id = h.id
            {d_filter}
            """,
            d_params,
        ).fetchone()

        case_rows = conn.execute(
            f"""
            SELECT c.stage, COUNT(*) AS cnt
            FROM cases c
            JOIN households h ON h.id = c.household_id
            {d_filter}
            GROUP BY c.stage
            """,
            d_params,
        ).fetchall()
        stage_counts = {s: 0 for s in CASE_STAGES}
        for r in case_rows:
            stage_counts[r["stage"]] = r["cnt"]
        total_cases = sum(stage_counts.values())
        verified_count = stage_counts.get("RESOLUTION VERIFIED", 0)
        open_cases = total_cases - verified_count

        msg_count = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM messages m
            JOIN households h ON h.id = m.household_id
            {d_filter}
            """,
            d_params,
        ).fetchone()[0]

        help_count = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM help_requests hr
            JOIN households h ON h.id = hr.household_id
            {d_filter}
            """,
            d_params,
        ).fetchone()[0]

        fb_rows = conn.execute(
            f"""
            SELECT af.verdict, COUNT(*) AS cnt
            FROM alert_feedback af
            JOIN households h ON h.id = af.household_id
            {d_filter}
            GROUP BY af.verdict
            """,
            d_params,
        ).fetchall()
        fb_counts = {"valid": 0, "invalid": 0, "needs_info": 0}
        for r in fb_rows:
            fb_counts[r["verdict"]] = r["cnt"]
        fb_total = sum(fb_counts.values())
        fb_valid_rate = round((fb_counts["valid"] / fb_total) * 100, 1) if fb_total else None

        latest_scan = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()

        # Priority alert queue preview
        alert_clause = (
            "WHERE f.flagged = 1 AND h.district = ?"
            if (district and district != "ALL")
            else "WHERE f.flagged = 1"
        )
        alerts = conn.execute(
            f"""
            SELECT h.id, h.name, h.district, h.mandal, h.shop_code, h.preferred_language, h.is_elderly,
                   f.priority, f.evidence_score, f.missed_months, f.possible_reason, f.reason_category,
                   f.auth_failures_total, c.stage AS case_stage, c.assigned_officer
            FROM households h
            JOIN findings f ON f.household_id = h.id
            LEFT JOIN cases c ON c.household_id = h.id
            {alert_clause}
            ORDER BY
                CASE WHEN h.id = 'MR1008' THEN 0 ELSE 1 END,
                CASE f.priority WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END,
                f.evidence_score DESC,
                h.id ASC
            LIMIT 12
            """,
            d_params,
        ).fetchall()

        # Recent activity
        act_clause = "WHERE h.district = ?" if (district and district != "ALL") else ""
        activity = conn.execute(
            f"""
            SELECT a.*
            FROM audit_events a
            LEFT JOIN households h ON h.id = a.household_id
            {act_clause}
            ORDER BY a.id DESC
            LIMIT 10
            """,
            d_params,
        ).fetchall()

        # District breakdown
        dist_rows = conn.execute(
            """
            SELECT h.district,
                   COUNT(*) AS total,
                   SUM(CASE WHEN f.flagged = 1 THEN 1 ELSE 0 END) AS flagged,
                   SUM(CASE WHEN c.stage = 'RESOLUTION VERIFIED' THEN 1 ELSE 0 END) AS resolved,
                   SUM(CASE WHEN c.id IS NOT NULL AND c.stage != 'RESOLUTION VERIFIED' THEN 1 ELSE 0 END) AS open_cases
            FROM households h
            LEFT JOIN findings f ON f.household_id = h.id
            LEFT JOIN cases c ON c.household_id = h.id
            GROUP BY h.district
            ORDER BY flagged DESC, h.district ASC
            """
        ).fetchall()

    return {
        "district_filter": district or "ALL",
        "counts": {
            "total_households": total_hh,
            "scanned_households": int(counts_row["scanned_count"] or 0),
            "flagged_alerts": int(counts_row["flagged_count"] or 0),
            "critical": int(counts_row["critical_count"] or 0),
            "high": int(counts_row["high_count"] or 0),
            "medium": int(counts_row["medium_count"] or 0),
            "total_cases": total_cases,
            "open_cases": open_cases,
            "verified_resolutions": verified_count,
            "scan_failed": int(counts_row["scan_failed_count"] or 0),
            "unknown_data": int(counts_row["unknown_data_count"] or 0),
            "simulated_messages": msg_count,
            "help_requests": help_count,
        },
        "stage_counts": stage_counts,
        "feedback_stats": {
            "total": fb_total,
            "valid": fb_counts["valid"],
            "invalid": fb_counts["invalid"],
            "needs_info": fb_counts["needs_info"],
            "valid_rate_pct": fb_valid_rate,
        },
        "latest_scan": (
            {
                "id": latest_scan["id"],
                "triggered_by": latest_scan["triggered_by"],
                "total_households": latest_scan["total_households"],
                "flagged_count": latest_scan["flagged_count"],
                "cases_created": latest_scan["cases_created"],
                "failed_count": latest_scan["failed_count"],
                "duration_ms": latest_scan["duration_ms"],
                "created_at": latest_scan["created_at"],
            }
            if latest_scan
            else None
        ),
        "priority_alerts": [dict(r) for r in alerts],
        "districts": [dict(r) for r in dist_rows],
        "recent_activity": [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "actor_name": r["actor_name"],
                "actor_role": r["actor_role"],
                "household_id": r["household_id"],
                "summary": r["summary"],
                "created_at": r["created_at"],
            }
            for r in activity
        ],
    }


# ── Households Search & Filters (R4, R11) ─────────────────────────────────────
@app.get("/api/households")
def list_households(
    search: str | None = Query(default=None),
    district: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    flagged_only: bool = Query(default=False),
    stage: str | None = Query(default=None),
    language: str | None = Query(default=None),
    reason: str | None = Query(default=None),
    unknown_only: bool = Query(default=False),
    scan_failed_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: dict = Depends(require_staff),
):
    clauses = []
    params: list = []

    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(h.id LIKE ? OR h.name LIKE ? OR h.shop_code LIKE ? OR h.mandal LIKE ?)")
        params.extend([like, like, like, like])
    if district and district != "ALL":
        clauses.append("h.district = ?")
        params.append(district)
    if priority and priority != "ALL":
        clauses.append("f.priority = ?")
        params.append(priority)
    if flagged_only:
        clauses.append("f.flagged = 1")
    if stage and stage != "ALL":
        if stage == "NO_CASE":
            clauses.append("c.id IS NULL")
        else:
            clauses.append("c.stage = ?")
            params.append(stage)
    if language and language != "ALL":
        clauses.append("h.preferred_language = ?")
        params.append(language)
    if reason and reason != "ALL":
        clauses.append("f.reason_category = ?")
        params.append(reason)
    if unknown_only:
        clauses.append("f.unknown_months_json != '[]' AND f.unknown_months_json IS NOT NULL")
    if scan_failed_only:
        clauses.append("f.scan_status = 'scan failed'")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with db_session() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM households h
            LEFT JOIN findings f ON f.household_id = h.id
            LEFT JOIN cases c ON c.household_id = h.id
            {where}
            """,
            params,
        ).fetchone()[0]

        rows = conn.execute(
            f"""
            SELECT h.id, h.name, h.district, h.mandal, h.shop_code, h.card_type,
                   h.preferred_language, h.household_size, h.is_elderly,
                   f.scan_status, f.flagged, f.missed_months, f.evidence_score,
                   f.priority, f.possible_reason, f.reason_category, f.unknown_months_json,
                   f.auth_failures_total,
                   c.id AS case_id, c.stage AS case_stage, c.assigned_officer,
                   (SELECT COUNT(*) FROM alert_feedback af WHERE af.household_id = h.id) AS feedback_count,
                   (SELECT COUNT(*) FROM help_requests hr WHERE hr.household_id = h.id) AS help_count
            FROM households h
            LEFT JOIN findings f ON f.household_id = h.id
            LEFT JOIN cases c ON c.household_id = h.id
            {where}
            ORDER BY
                CASE WHEN h.id = 'MR1008' THEN 0 ELSE 1 END,
                COALESCE(f.flagged, 0) DESC,
                CASE COALESCE(f.priority, 'Low')
                    WHEN 'Critical' THEN 1
                    WHEN 'High' THEN 2
                    WHEN 'Medium' THEN 3
                    ELSE 4
                END,
                COALESCE(f.evidence_score, 0) DESC,
                h.id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

    items = []
    for r in rows:
        unk = json.loads(r["unknown_months_json"] or "[]")
        items.append(
            {
                "id": r["id"],
                "name": r["name"],
                "district": r["district"],
                "mandal": r["mandal"],
                "shop_code": r["shop_code"],
                "card_type": r["card_type"],
                "preferred_language": r["preferred_language"],
                "household_size": r["household_size"],
                "is_elderly": bool(r["is_elderly"]),
                "scan_status": r["scan_status"] or "pending",
                "flagged": bool(r["flagged"]),
                "missed_months": r["missed_months"] or 0,
                "evidence_score": r["evidence_score"] or 0,
                "priority": r["priority"] or "Low",
                "possible_reason": r["possible_reason"] or "Pending scan",
                "reason_category": r["reason_category"] or "none",
                "unknown_months_count": len(unk),
                "auth_failures_total": r["auth_failures_total"] or 0,
                "case_id": r["case_id"],
                "case_stage": r["case_stage"],
                "assigned_officer": r["assigned_officer"],
                "feedback_count": r["feedback_count"],
                "help_count": r["help_count"],
            }
        )
    return {"total": total, "items": items}


# ── Household Investigation Detail (R4, R10) ──────────────────────────────────
@app.get("/api/households/{household_id}")
def get_household_detail(household_id: str, user: dict = Depends(require_staff)):
    hh_id = household_id.strip().upper()
    with db_session() as conn:
        hh = conn.execute("SELECT * FROM households WHERE id = ?", (hh_id,)).fetchone()
        if not hh:
            raise HTTPException(status_code=404, detail=f"Household {hh_id} not found.")
        hh_dict = dict(hh)
        hh_dict["is_elderly"] = bool(hh_dict["is_elderly"])

        txs = [
            dict(r)
            for r in conn.execute(
                "SELECT month, status, auth_failures, shop_code, note FROM transactions WHERE household_id = ? ORDER BY month ASC",
                (hh_id,),
            ).fetchall()
        ]
        finding_row = conn.execute("SELECT * FROM findings WHERE household_id = ?", (hh_id,)).fetchone()
        finding = _serialize_finding(dict(finding_row)) if finding_row else None

        case_row = conn.execute("SELECT * FROM cases WHERE household_id = ?", (hh_id,)).fetchone()
        case = dict(case_row) if case_row else None
        case_events = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM case_events WHERE household_id = ? ORDER BY id ASC", (hh_id,)
                ).fetchall()
            ]
            if case
            else []
        )
        messages = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM messages WHERE household_id = ? ORDER BY id DESC", (hh_id,)
            ).fetchall()
        ]
        feedback = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM alert_feedback WHERE household_id = ? ORDER BY id DESC", (hh_id,)
            ).fetchall()
        ]
        help_requests = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM help_requests WHERE household_id = ? ORDER BY id DESC", (hh_id,)
            ).fetchall()
        ]
        latest_scan_id = finding["last_scan_id"] if finding else None
        agent_trace = []
        if latest_scan_id:
            agent_trace = [
                {
                    "step_number": r["step_number"],
                    "agent_name": r["agent_name"],
                    "status": r["status"],
                    "output": json.loads(r["output_json"] or "{}"),
                    "error_message": r["error_message"],
                    "duration_ms": r["duration_ms"],
                    "created_at": r["created_at"],
                }
                for r in conn.execute(
                    """
                    SELECT * FROM agent_runs
                    WHERE scan_id = ? AND household_id = ?
                    ORDER BY step_number ASC
                    """,
                    (latest_scan_id, hh_id),
                ).fetchall()
            ]

    next_stage = None
    if case and case["stage"] in CASE_STAGES:
        idx = CASE_STAGES.index(case["stage"])
        if idx + 1 < len(CASE_STAGES):
            next_stage = CASE_STAGES[idx + 1]

    timeline = _build_eight_stage_timeline(hh_dict, txs, finding, case, case_events, messages)

    return {
        "household": hh_dict,
        "transactions": txs,
        "finding": finding,
        "case": case,
        "next_stage": next_stage,
        "case_events": case_events,
        "messages": messages,
        "feedback": feedback,
        "help_requests": help_requests,
        "agent_trace": agent_trace,
        "eight_stage_timeline": timeline,
    }


# ── Simulated Message Approval (R5) ───────────────────────────────────────────
@app.post("/api/households/{household_id}/message")
def save_simulated_message(
    household_id: str,
    payload: MessageRequest,
    user: dict = Depends(require_officer),
):
    hh_id = household_id.strip().upper()
    now = utc_now_iso()
    with db_session() as conn:
        hh = conn.execute("SELECT id, name FROM households WHERE id = ?", (hh_id,)).fetchone()
        if not hh:
            raise HTTPException(status_code=404, detail=f"Household {hh_id} not found.")
        case = conn.execute("SELECT id FROM cases WHERE household_id = ?", (hh_id,)).fetchone()
        case_id = case["id"] if case else None
        cur = conn.execute(
            """
            INSERT INTO messages (household_id, case_id, language, body, status, approved_by, created_at)
            VALUES (?, ?, ?, ?, 'SIMULATED', ?, ?)
            """,
            (hh_id, case_id, payload.language, payload.body.strip(), user["name"], now),
        )
        msg_id = cur.lastrowid
        log_audit(
            conn,
            event_type="MESSAGE_APPROVED_SIMULATED",
            actor_name=user["name"],
            actor_role=user["role"],
            household_id=hh_id,
            summary=f"Approved {LANGUAGES[payload.language]} draft message (recorded as SIMULATED, not sent).",
            details={"message_id": msg_id, "language": payload.language, "status": "SIMULATED"},
        )
    return {
        "id": msg_id,
        "household_id": hh_id,
        "language": payload.language,
        "body": payload.body.strip(),
        "status": "SIMULATED",
        "approved_by": user["name"],
        "created_at": now,
    }


# ── Case Creation & Strict Linear Workflow (R6) ───────────────────────────────
@app.post("/api/households/{household_id}/case")
def create_case(
    household_id: str,
    payload: CaseCreateRequest,
    user: dict = Depends(require_officer),
):
    hh_id = household_id.strip().upper()
    remark = payload.remark.strip()
    now = utc_now_iso()
    with db_session() as conn:
        hh = conn.execute("SELECT id FROM households WHERE id = ?", (hh_id,)).fetchone()
        if not hh:
            raise HTTPException(status_code=404, detail=f"Household {hh_id} not found.")
        existing = conn.execute("SELECT id, stage FROM cases WHERE household_id = ?", (hh_id,)).fetchone()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"Case #{existing['id']} already exists for {hh_id} (stage: {existing['stage']}).",
            )
        cur = conn.execute(
            """
            INSERT INTO cases (household_id, stage, assigned_officer, created_by, created_source, created_at, updated_at)
            VALUES (?, 'DETECTED', NULL, ?, 'manual', ?, ?)
            """,
            (hh_id, user["name"], now, now),
        )
        case_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO case_events (case_id, household_id, from_stage, to_stage, actor_name, actor_role, assigned_officer, remark, created_at)
            VALUES (?, ?, NULL, 'DETECTED', ?, ?, NULL, ?, ?)
            """,
            (case_id, hh_id, user["name"], user["role"], remark, now),
        )
        log_audit(
            conn,
            event_type="CASE_CREATED_MANUAL",
            actor_name=user["name"],
            actor_role=user["role"],
            household_id=hh_id,
            summary=f"Manually created case #{case_id} in DETECTED state.",
            details={"case_id": case_id, "remark": remark},
        )
    return {"id": case_id, "household_id": hh_id, "stage": "DETECTED", "created_at": now}


@app.post("/api/households/{household_id}/advance")
def advance_case(
    household_id: str,
    payload: CaseAdvanceRequest,
    user: dict = Depends(require_officer),
):
    hh_id = household_id.strip().upper()
    remark = payload.remark.strip()
    if not remark:
        raise HTTPException(status_code=400, detail="A remark is required for every officer action.")
    now = utc_now_iso()

    with db_session() as conn:
        case = conn.execute("SELECT * FROM cases WHERE household_id = ?", (hh_id,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"No case found for {hh_id}. Create a case first.")

        current_stage = case["stage"]
        idx = CASE_STAGES.index(current_stage)
        if idx >= len(CASE_STAGES) - 1:
            raise HTTPException(status_code=400, detail="Case is already at RESOLUTION VERIFIED.")

        next_stage = CASE_STAGES[idx + 1]
        if payload.target_stage and payload.target_stage != next_stage:
            raise HTTPException(
                status_code=400,
                detail=f"Stages cannot be skipped. Next valid stage from {current_stage} is {next_stage}.",
            )

        assigned_officer = case["assigned_officer"]
        if next_stage == "ASSIGNED":
            requested_officer = (payload.officer_name or "").strip()
            if not requested_officer:
                raise HTTPException(
                    status_code=400,
                    detail="Officer name is required when assigning a case.",
                )
            assigned_officer = requested_officer
        elif payload.officer_name and payload.officer_name.strip():
            assigned_officer = payload.officer_name.strip()

        conn.execute(
            """
            UPDATE cases
            SET stage = ?, assigned_officer = ?, updated_at = ?
            WHERE id = ?
            """,
            (next_stage, assigned_officer, now, case["id"]),
        )
        conn.execute(
            """
            INSERT INTO case_events (case_id, household_id, from_stage, to_stage, actor_name, actor_role, assigned_officer, remark, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case["id"],
                hh_id,
                current_stage,
                next_stage,
                user["name"],
                user["role"],
                assigned_officer,
                remark,
                now,
            ),
        )
        log_audit(
            conn,
            event_type="CASE_STAGE_ADVANCED",
            actor_name=user["name"],
            actor_role=user["role"],
            household_id=hh_id,
            summary=f"Case #{case['id']} moved {current_stage} → {next_stage}.",
            details={
                "case_id": case["id"],
                "from_stage": current_stage,
                "to_stage": next_stage,
                "assigned_officer": assigned_officer,
                "remark": remark,
            },
        )
    return {
        "case_id": case["id"],
        "household_id": hh_id,
        "from_stage": current_stage,
        "stage": next_stage,
        "assigned_officer": assigned_officer,
        "updated_at": now,
    }


# ── Officer Feedback on Alerts (R7 — Full DB Storage + Evaluation Stats) ─────
@app.post("/api/households/{household_id}/feedback")
def submit_feedback(
    household_id: str,
    payload: FeedbackRequest,
    user: dict = Depends(require_officer),
):
    hh_id = household_id.strip().upper()
    officer_name = (payload.officer_name or "").strip() or user["name"]
    comment = payload.comment.strip()
    now = utc_now_iso()
    with db_session() as conn:
        hh = conn.execute("SELECT id FROM households WHERE id = ?", (hh_id,)).fetchone()
        if not hh:
            raise HTTPException(status_code=404, detail=f"Household {hh_id} not found.")
        cur = conn.execute(
            """
            INSERT INTO alert_feedback (household_id, verdict, comment, officer_name, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (hh_id, payload.verdict, comment, officer_name, now),
        )
        fb_id = cur.lastrowid
        log_audit(
            conn,
            event_type="OFFICER_FEEDBACK_RECORDED",
            actor_name=officer_name,
            actor_role=user["role"],
            household_id=hh_id,
            summary=f"Officer feedback '{payload.verdict}' saved for alert evaluation.",
            details={"feedback_id": fb_id, "verdict": payload.verdict, "comment": comment},
        )
    return {
        "id": fb_id,
        "household_id": hh_id,
        "verdict": payload.verdict,
        "comment": comment,
        "officer_name": officer_name,
        "created_at": now,
    }


@app.get("/api/feedback")
def list_feedback(user: dict = Depends(require_staff)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT af.*, h.name, h.district, f.priority, f.evidence_score
            FROM alert_feedback af
            JOIN households h ON h.id = af.household_id
            LEFT JOIN findings f ON f.household_id = af.household_id
            ORDER BY af.id DESC
            LIMIT 100
            """
        ).fetchall()
    items = [dict(r) for r in rows]
    valid = sum(1 for i in items if i["verdict"] == "valid")
    invalid = sum(1 for i in items if i["verdict"] == "invalid")
    needs_info = sum(1 for i in items if i["verdict"] == "needs_info")
    total = len(items)
    return {
        "stats": {
            "total": total,
            "valid": valid,
            "invalid": invalid,
            "needs_info": needs_info,
            "valid_rate_pct": round((valid / total) * 100, 1) if total else None,
        },
        "items": items,
    }


# ── Insights & District Report (R12) ──────────────────────────────────────────
@app.get("/api/insights")
def get_insights(user: dict = Depends(require_staff)):
    with db_session() as conn:
        insight = run_insight(conn)
    return insight


@app.get("/api/insights/export")
def export_insights_csv(user: dict = Depends(require_staff)):
    with db_session() as conn:
        insight = run_insight(conn)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "District",
            "Total Households",
            "Flagged Alerts",
            "Open Alerts",
            "Resolved",
            "Critical",
            "High",
            "Medium",
            "Biometric Failures",
            "Unknown Data Households",
            "Scan Failed",
            "Avg Evidence Score",
            "Top Possible Barrier",
        ]
    )
    for d in insight["districts"]:
        writer.writerow(
            [
                d["district"],
                d["total_households"],
                d["flagged"],
                d["open_alerts"],
                d["resolved"],
                d["critical"],
                d["high"],
                d["medium"],
                d["biometric_count"],
                d["unknown_data_households"],
                d["scan_failed"],
                d["avg_evidence_score"],
                d["top_reason_label"],
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="aegis_x_district_report.csv"'},
    )


# ── Audit Log & Demo Reset (R8) ───────────────────────────────────────────────
@app.get("/api/audit")
def list_audit_events(
    event_type: str | None = Query(default=None),
    household_id: str | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
    user: dict = Depends(require_staff),
):
    clauses = []
    params: list = []
    if event_type and event_type != "ALL":
        clauses.append("event_type = ?")
        params.append(event_type)
    if household_id and household_id.strip():
        clauses.append("household_id = ?")
        params.append(household_id.strip().upper())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM audit_events {where} ORDER BY id DESC LIMIT ?",
            [*params, limit],
        ).fetchall()
        event_types = [
            r[0]
            for r in conn.execute("SELECT DISTINCT event_type FROM audit_events ORDER BY event_type ASC").fetchall()
        ]
    return {
        "event_types": event_types,
        "events": [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "actor_name": r["actor_name"],
                "actor_role": r["actor_role"],
                "household_id": r["household_id"],
                "summary": r["summary"],
                "details": json.loads(r["details_json"] or "{}"),
                "created_at": r["created_at"],
            }
            for r in rows
        ],
    }


@app.post("/api/reset")
def reset_demo(user: dict = Depends(require_admin)):
    with db_session() as conn:
        reset_all_tables(conn)
        seed_info = seed_database(conn, total=200)
        log_audit(
            conn,
            event_type="DEMO_RESET",
            actor_name=user["name"],
            actor_role=user["role"],
            summary="Demo reset to clean starting state (200 synthetic households, pre-scan).",
            details=seed_info,
        )
    return {
        "ok": True,
        "message": "Demo reset complete. 200 synthetic households restored to pre-scan state.",
        **seed_info,
    }


# ── Beneficiary Portal (R9 — Own Household Only, Full te/hi/en UI) ────────────
@app.get("/api/beneficiary/me")
def beneficiary_portal(
    lang: Literal["te", "hi", "en"] | None = Query(default=None),
    user: dict = Depends(require_beneficiary),
):
    hh_id = user["household_id"]
    with db_session() as conn:
        hh = conn.execute("SELECT * FROM households WHERE id = ?", (hh_id,)).fetchone()
        if not hh:
            raise HTTPException(status_code=404, detail="Household record not found.")
        txs = [
            dict(r)
            for r in conn.execute(
                "SELECT month, status, auth_failures, note FROM transactions WHERE household_id = ? ORDER BY month ASC",
                (hh_id,),
            ).fetchall()
        ]
        finding_row = conn.execute("SELECT * FROM findings WHERE household_id = ?", (hh_id,)).fetchone()
        case_row = conn.execute(
            "SELECT id, stage, assigned_officer, updated_at FROM cases WHERE household_id = ?",
            (hh_id,),
        ).fetchone()
        messages = [
            dict(r)
            for r in conn.execute(
                "SELECT id, language, body, status, approved_by, created_at FROM messages WHERE household_id = ? ORDER BY id DESC",
                (hh_id,),
            ).fetchall()
        ]
        help_requests = [
            dict(r)
            for r in conn.execute(
                "SELECT id, language, category, message, status, created_at FROM help_requests WHERE household_id = ? ORDER BY id DESC",
                (hh_id,),
            ).fetchall()
        ]

    selected_lang = lang or hh["preferred_language"]
    reason_cat = finding_row["reason_category"] if finding_row else "none"
    unknown_months = json.loads(finding_row["unknown_months_json"] or "[]") if finding_row else []
    scan_status = finding_row["scan_status"] if finding_row else "pending"
    flagged = bool(finding_row["flagged"]) if finding_row else False

    return {
        "language": selected_lang,
        "labels": BENEFICIARY_UI[selected_lang],
        "household": {
            "id": hh["id"],
            "name": hh["name"],
            "district": hh["district"],
            "mandal": hh["mandal"],
            "shop_code": hh["shop_code"],
            "card_type": hh["card_type"],
            "preferred_language": hh["preferred_language"],
            "household_size": hh["household_size"],
        },
        "status": {
            "scan_status": scan_status,
            "flagged": flagged,
            "missed_months": finding_row["missed_months"] if finding_row else 0,
            "unknown_months": unknown_months,
            "reason_category": reason_cat,
            "possible_barrier_localized": REASON_LABELS.get(reason_cat, REASON_LABELS["none"])[selected_lang],
        },
        "transactions": txs,
        "case": dict(case_row) if case_row else None,
        "messages": messages,
        "help_requests": help_requests,
    }


@app.post("/api/beneficiary/help-request")
def submit_help_request(
    payload: HelpRequestCreate,
    user: dict = Depends(require_beneficiary),
):
    hh_id = user["household_id"]
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO help_requests (household_id, language, category, message, status, created_at)
            VALUES (?, ?, ?, ?, 'SUBMITTED', ?)
            """,
            (hh_id, payload.language, payload.category, payload.message.strip(), now),
        )
        req_id = cur.lastrowid
        log_audit(
            conn,
            event_type="BENEFICIARY_HELP_REQUEST",
            actor_name=user["name"],
            actor_role="beneficiary",
            household_id=hh_id,
            summary=f"Beneficiary submitted '{payload.category}' help request ({LANGUAGES[payload.language]}).",
            details={"request_id": req_id, "category": payload.category, "language": payload.language},
        )
    return {
        "id": req_id,
        "household_id": hh_id,
        "language": payload.language,
        "category": payload.category,
        "message": payload.message.strip(),
        "status": "SUBMITTED",
        "created_at": now,
        "confirmation": BENEFICIARY_UI[payload.language]["help_success"],
    }


# ── Sarvam AI Speech-to-Text (Audio -> Editable Draft/Remark Text) ────────────
@app.get("/api/stt/status")
def stt_status(user: dict = Depends(get_current_user)):
    return get_stt_status()


@app.post("/api/stt/transcribe")
async def stt_transcribe(
    file: UploadFile = File(...),
    language: str = Form(default="auto"),
    mode: str = Form(default="transcribe"),
    household_id: str | None = Form(default=None),
    user: dict = Depends(get_current_user),
):
    target_hh = (household_id or "").strip().upper() or user.get("household_id")
    if user["role"] == "beneficiary":
        if target_hh and target_hh != user["household_id"]:
            raise HTTPException(
                status_code=403,
                detail="Access denied. Beneficiaries can only transcribe audio for their own household.",
            )
        target_hh = user["household_id"]

    audio_bytes = await file.read()
    try:
        result = await transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "recording.webm",
            content_type=file.content_type,
            language=language,
            mode=mode,
        )
    except STTError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    with db_session() as conn:
        log_audit(
            conn,
            event_type="SPEECH_TRANSCRIBED",
            actor_name=user["name"],
            actor_role=user["role"],
            household_id=target_hh,
            summary=(
                f"Transcribed voice input via {result['provider']} ({result['model']}, "
                f"{result['detected_language_code']}, {len(result['transcript'])} chars)."
            ),
            details={
                "provider": result["provider"],
                "model": result["model"],
                "mode": result["mode"],
                "requested_language_code": result["requested_language_code"],
                "detected_language_code": result["detected_language_code"],
                "duration_ms": result["duration_ms"],
                "transcript_length": len(result["transcript"]),
                "request_id": result["request_id"],
            },
        )
    return result


# ── Simultaneous Speech-to-Speech Voice Agent (Sarvam STT + LLM + TTS) ───────
def _load_household_context(conn, household_id: str | None) -> dict | None:
    if not household_id:
        return None
    row = conn.execute(
        """
        SELECT h.id, h.name, h.district, h.mandal, h.shop_code, h.preferred_language, h.is_elderly,
               f.missed_months, f.unknown_months_json, f.possible_reason, f.reason_category,
               c.stage AS case_stage, c.assigned_officer
        FROM households h
        LEFT JOIN findings f ON f.household_id = h.id
        LEFT JOIN cases c ON c.household_id = h.id
        WHERE h.id = ?
        """,
        (household_id.strip().upper(),),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["unknown_months"] = json.loads(d.pop("unknown_months_json") or "[]")
    d["is_elderly"] = bool(d["is_elderly"])
    return d


@app.get("/api/voice-agent/status")
def voice_agent_status(user: dict = Depends(get_current_user)):
    return get_voice_agent_status()


@app.post("/api/voice-agent/tts")
async def voice_agent_tts(payload: TTSRequest, user: dict = Depends(get_current_user)):
    res = await synthesize_speech_sarvam(payload.text, payload.language)
    return res


@app.post("/api/voice-agent/turn")
async def voice_agent_turn(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    language: str = Form(default="auto"),
    household_id: str | None = Form(default=None),
    history_json: str = Form(default="[]"),
    auto_speak: bool = Form(default=True),
    use_llm: bool = Form(default=True),
    user: dict = Depends(get_current_user),
):
    target_hh = (household_id or "").strip().upper() or user.get("household_id")
    if user["role"] == "beneficiary":
        if target_hh and target_hh != user["household_id"]:
            raise HTTPException(
                status_code=403,
                detail="Access denied. Beneficiaries can only use the voice agent for their own household.",
            )
        target_hh = user["household_id"]

    try:
        history = json.loads(history_json or "[]")
        if not isinstance(history, list):
            history = []
    except Exception:
        history = []

    with db_session() as conn:
        hh_ctx = _load_household_context(conn, target_hh)

    audio_bytes = await file.read() if file is not None else None
    try:
        result = await process_voice_turn(
            audio_bytes=audio_bytes,
            filename=(file.filename if file else "voice.webm") or "voice.webm",
            content_type=(file.content_type if file else "audio/webm"),
            typed_text=text,
            language=language,
            household_context=hh_ctx,
            history=history,
            auto_speak=auto_speak,
            use_llm=use_llm,
        )
    except STTError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    with db_session() as conn:
        log_audit(
            conn,
            event_type="VOICE_AGENT_TURN",
            actor_name=user["name"],
            actor_role=user["role"],
            household_id=target_hh,
            summary=(
                f"Voice agent ({result['language_code']}) classified '{result['category']}' "
                f"and replied via {result['reply_source']} ({result['timings_ms']['total_ms']} ms)."
            ),
            details={
                "language": result["language"],
                "language_code": result["language_code"],
                "category": result["category"],
                "confidence": result["confidence"],
                "reply_source": result["reply_source"],
                "has_tts_audio": bool(result.get("audio_base64")),
                "timings_ms": result["timings_ms"],
            },
        )
    return result

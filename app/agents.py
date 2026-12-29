"""7-step rule-based AEGIS X multi-agent orchestrator.

Steps:
  1. Sentinel     — Six months of transactions -> trailing months without collection
  2. Oracle       — Gap & earlier history -> flag or no flag, with explanation
  3. Investigator — Auth & data-quality evidence -> possible reason, evidence, missing info
  4. Priority     — Duration, evidence, accessibility -> review urgency & evidence score
  5. Samvad       — Finding & preferred language -> simulated draft messages (te/hi/en)
  6. Rescue       — Flagged finding -> idempotent case in DETECTED state
  7. Insight      — All open alerts -> repeated problems & clusters by district

Agent boundary:
  May read records, create a DETECTED case, and draft text.
  Only an officer may approve a message, assign, advance, or close a case.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter, defaultdict

from app.config import DEFAULT_RULES, MONTH_LABELS, DetectionRules
from app.database import log_audit, utc_now_iso
from app.i18n import REASON_LABELS, generate_samvad_drafts


def _ms_since(start: float) -> int:
    return max(0, int((time.perf_counter() - start) * 1000))


# ── Step 1: Sentinel ──────────────────────────────────────────────────────────
def run_sentinel(transactions: list[dict]) -> dict:
    """Inspect 6 months of transactions. Unknown records do NOT count as missed."""
    ordered = sorted(transactions, key=lambda t: t["month"])
    unknown_months = [t["month"] for t in ordered if t["status"] == "unknown"]

    # Walk backwards to count consecutive trailing missed months.
    # Rule: Unknown data does NOT count as missed!
    trailing_missed = 0
    gap_start_idx = len(ordered)
    for idx in range(len(ordered) - 1, -1, -1):
        status = ordered[idx]["status"]
        if status == "missed":
            trailing_missed += 1
            gap_start_idx = idx
        elif status == "unknown":
            # Stop counting missed; do NOT treat unknown as missed
            break
        else:
            break

    # Earlier history = months strictly before the trailing missed gap
    earlier_tx = ordered[:gap_start_idx]
    earlier_known = [t for t in earlier_tx if t["status"] in ("collected", "missed")]
    earlier_collected = [t for t in earlier_known if t["status"] == "collected"]
    earlier_rate = (len(earlier_collected) / len(earlier_known)) if earlier_known else 0.0

    missed_months_list = [t["month"] for t in ordered[gap_start_idx:] if t["status"] == "missed"]
    auth_failures_total = sum(int(t["auth_failures"]) for t in ordered if t["status"] != "unknown")
    auth_failures_in_gap = sum(
        int(t["auth_failures"]) for t in ordered[gap_start_idx:] if t["status"] == "missed"
    )

    return {
        "months_examined": len(ordered),
        "trailing_missed_months": trailing_missed,
        "missed_months_list": missed_months_list,
        "earlier_collected_count": len(earlier_collected),
        "earlier_known_count": len(earlier_known),
        "earlier_collection_rate": round(earlier_rate, 4),
        "unknown_months": unknown_months,
        "auth_failures_total": auth_failures_total,
        "auth_failures_in_gap": auth_failures_in_gap,
    }


# ── Step 2: Oracle ────────────────────────────────────────────────────────────
def run_oracle(sentinel: dict, rules: DetectionRules = DEFAULT_RULES) -> dict:
    """Flag if >= min_consecutive_missed_months AND >= min_earlier_collection_rate."""
    missed = sentinel["trailing_missed_months"]
    rate = sentinel["earlier_collection_rate"]
    unknown = sentinel["unknown_months"]

    regular_earlier = (
        sentinel["earlier_known_count"] > 0
        and rate >= rules.min_earlier_collection_rate
    )
    flagged = (missed >= rules.min_consecutive_missed_months) and regular_earlier

    pct = int(round(rate * 100))
    if flagged:
        explanation = (
            f"Flagged: {missed} consecutive trailing missed month(s) after "
            f"{pct}% regular collection ({sentinel['earlier_collected_count']}/"
            f"{sentinel['earlier_known_count']} known earlier months). "
            "Needs human review — not proof of denial or fraud."
        )
    elif unknown and missed == 0:
        explanation = (
            f"Not flagged: {len(unknown)} month(s) have missing/unknown records, "
            "which do not count as missed."
        )
    elif unknown and missed < rules.min_consecutive_missed_months:
        explanation = (
            f"Not flagged: {missed} confirmed missed month(s) is below threshold "
            f"({rules.min_consecutive_missed_months}); {len(unknown)} unknown month(s) "
            "were excluded from the missed count."
        )
    elif missed == 1:
        explanation = (
            "Not flagged: single missed month does not meet the persistent gap rule "
            f"(>= {rules.min_consecutive_missed_months} consecutive months)."
        )
    elif missed >= rules.min_consecutive_missed_months and not regular_earlier:
        explanation = (
            f"Not flagged: {missed} missed month(s), but earlier collection rate ({pct}%) "
            f"is below the {int(rules.min_earlier_collection_rate * 100)}% baseline threshold."
        )
    else:
        explanation = (
            f"Not flagged: regular collection recorded ({sentinel['earlier_collected_count']}/"
            f"{sentinel['earlier_known_count']} known earlier months)."
        )

    return {
        "flagged": flagged,
        "regular_earlier_collection": regular_earlier,
        "explanation": explanation,
        "thresholds_applied": {
            "min_consecutive_missed_months": rules.min_consecutive_missed_months,
            "min_earlier_collection_rate": rules.min_earlier_collection_rate,
        },
    }


# ── Step 3: Investigator ──────────────────────────────────────────────────────
def run_investigator(
    household: dict,
    transactions: list[dict],
    sentinel: dict,
    oracle: dict,
    rules: DetectionRules = DEFAULT_RULES,
) -> dict:
    """Gather authentication & data-quality evidence. Always label reasons as POSSIBLE."""
    evidence: list[str] = []
    missing_info: list[str] = []

    missed = sentinel["trailing_missed_months"]
    unknown = sentinel["unknown_months"]
    auth_total = sentinel["auth_failures_total"]
    notes_lower = " ".join((t.get("note") or "").lower() for t in transactions if t["status"] == "missed")

    if missed > 0:
        month_names = ", ".join(MONTH_LABELS.get(m, m) for m in sentinel["missed_months_list"])
        evidence.append(f"{missed} confirmed missed month(s): {month_names}.")

    if sentinel["earlier_known_count"] > 0:
        pct = int(round(sentinel["earlier_collection_rate"] * 100))
        evidence.append(
            f"Earlier collection rate: {pct}% ({sentinel['earlier_collected_count']}/{sentinel['earlier_known_count']} known months)."
        )

    if auth_total > 0:
        evidence.append(f"{auth_total} recorded biometric authentication failure(s) in the 6-month window.")

    if household.get("is_elderly"):
        evidence.append("Household is marked as elderly / senior citizen — higher accessibility sensitivity.")

    if unknown:
        unk_labels = ", ".join(MONTH_LABELS.get(m, m) for m in unknown)
        missing_info.append(
            f"No reliable transaction record for: {unk_labels} (excluded from missed count)."
        )

    # Determine possible reason (always framed as hypothesis, never fact/fraud)
    if oracle["flagged"]:
        if auth_total >= rules.min_auth_failures_for_biometric:
            reason_category = "biometric_failure"
            missing_info.append("ePoS fingerprint sensor health status not recorded.")
            missing_info.append("Alternate authentication / nominee option usage not recorded.")
            missing_info.append("Portability (collection at another shop) check pending.")
        elif "epos" in notes_lower or "offline" in notes_lower or "connectivity" in notes_lower:
            reason_category = "epos_fault"
            evidence.append("Shop log notes reference possible ePoS or connectivity fault.")
            missing_info.append("District ePoS downtime log not yet cross-checked.")
            missing_info.append("Portability (collection at another shop) check pending.")
        elif "stock" in notes_lower:
            reason_category = "stock_gap"
            evidence.append("Transaction notes reference possible stock availability gap.")
            missing_info.append("Fair Price Shop closing stock register not yet linked.")
        elif "mobility" in notes_lower or "distance" in (household.get("accessibility_note") or "").lower():
            reason_category = "mobility_access"
            evidence.append(f"Accessibility note: {household.get('accessibility_note')}.")
            missing_info.append("Caregiver or doorstep delivery availability not confirmed.")
        else:
            reason_category = "migration_portability"
            missing_info.append("One Nation One Ration Card (ONORC) portability log not yet linked.")
            missing_info.append("Temporary migration status unverified.")
    elif unknown and missed == 0:
        reason_category = "unknown_data"
    elif unknown and missed > 0:
        reason_category = "unknown_data"
        missing_info.append("Cannot confirm gap length until missing month feeds arrive.")
    elif missed == 1:
        reason_category = "single_month_gap"
        missing_info.append("Next billing cycle needed to check whether gap persists.")
    elif missed >= rules.min_consecutive_missed_months and not oracle["regular_earlier_collection"]:
        reason_category = "irregular_history"
        missing_info.append("Context on earlier missed months is unavailable.")
    else:
        reason_category = "none"

    if not missing_info:
        missing_info.append("No major data gaps noted in the synthetic 6-month feed.")

    return {
        "reason_category": reason_category,
        "possible_reason": REASON_LABELS[reason_category]["en"],
        "evidence": evidence,
        "missing_info": missing_info,
    }


# ── Step 4: Priority ──────────────────────────────────────────────────────────
def run_priority(
    household: dict,
    sentinel: dict,
    oracle: dict,
    rules: DetectionRules = DEFAULT_RULES,
) -> dict:
    """Compute evidence score (0..90, NOT a probability) and review priority."""
    missed = sentinel["trailing_missed_months"]
    auth_fail = sentinel["auth_failures_total"] >= rules.min_auth_failures_for_biometric
    regular = oracle["regular_earlier_collection"]

    if missed == 0:
        score = 0
        breakdown = {
            "base": 0,
            "missed_months_points": 0,
            "biometric_points": 0,
            "regular_history_points": 0,
            "raw_total": 0,
            "capped_at": rules.score_cap,
            "final_score": 0,
            "note": "Zero with no confirmed missed month. Not a probability.",
        }
    else:
        base = rules.score_base
        missed_pts = rules.score_per_missed_month * missed
        bio_pts = rules.score_biometric_bonus if auth_fail else 0
        reg_pts = rules.score_regular_history_bonus if regular else 0
        raw_total = base + missed_pts + bio_pts + reg_pts
        score = min(rules.score_cap, raw_total)
        breakdown = {
            "base": base,
            "missed_months_points": missed_pts,
            "biometric_points": bio_pts,
            "regular_history_points": reg_pts,
            "raw_total": raw_total,
            "capped_at": rules.score_cap,
            "final_score": score,
            "note": "Evidence score is a rule-based sum capped at 90. It is not a probability.",
        }

    # Priority rules apply to flagged alerts only
    if not oracle["flagged"]:
        priority = "Low"
        priority_reason = "Not flagged under current detection rules."
    elif missed >= rules.critical_missed_months:
        priority = "Critical"
        priority_reason = f"{missed} or more consecutive missed months."
    elif auth_fail and household.get("is_elderly"):
        priority = "Critical"
        priority_reason = "Recorded biometric authentication failures in an elderly household."
    elif auth_fail:
        priority = "High"
        priority_reason = "Recorded biometric authentication failures (2 or more)."
    else:
        priority = "Medium"
        priority_reason = "Flagged persistent interruption without repeated biometric failures."

    return {
        "evidence_score": score,
        "score_breakdown": breakdown,
        "priority": priority,
        "priority_reason": priority_reason,
    }


# ── Step 5: Samvad ────────────────────────────────────────────────────────────
def run_samvad(
    household: dict,
    sentinel: dict,
    oracle: dict,
    investigator: dict,
) -> dict:
    """Draft editable outreach messages in Telugu, Hindi, and English (simulated only)."""
    if not oracle["flagged"]:
        return {
            "preferred_language": household["preferred_language"],
            "draft_te": "",
            "draft_hi": "",
            "draft_en": "",
            "status": "SKIPPED_NOT_FLAGGED",
        }
    drafts = generate_samvad_drafts(
        household_id=household["id"],
        name=household["name"],
        shop_code=household["shop_code"],
        missed_months=sentinel["trailing_missed_months"],
        reason_category=investigator["reason_category"],
    )
    return {
        "preferred_language": household["preferred_language"],
        "draft_te": drafts["te"],
        "draft_hi": drafts["hi"],
        "draft_en": drafts["en"],
        "status": "DRAFT_READY_SIMULATED",
    }


# ── Step 6: Rescue ────────────────────────────────────────────────────────────
def run_rescue(
    conn: sqlite3.Connection,
    household: dict,
    oracle: dict,
    priority: dict,
    investigator: dict,
    now: str,
) -> dict:
    """Create a DETECTED case for flagged households. Strictly idempotent."""
    if not oracle["flagged"]:
        return {"action": "none", "case_id": None, "stage": None}

    existing = conn.execute(
        "SELECT id, stage FROM cases WHERE household_id = ?",
        (household["id"],),
    ).fetchone()

    if existing:
        return {
            "action": "existing_skipped",
            "case_id": existing["id"],
            "stage": existing["stage"],
        }

    cur = conn.execute(
        """
        INSERT INTO cases (household_id, stage, assigned_officer, created_by, created_source, created_at, updated_at)
        VALUES (?, 'DETECTED', NULL, 'Rescue Agent', 'agent', ?, ?)
        """,
        (household["id"], now, now),
    )
    case_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO case_events (case_id, household_id, from_stage, to_stage, actor_name, actor_role, assigned_officer, remark, created_at)
        VALUES (?, ?, NULL, 'DETECTED', 'Rescue Agent', 'agent', NULL, ?, ?)
        """,
        (
            case_id,
            household["id"],
            f"Auto-opened by Rescue Agent ({priority['priority']} priority, score {priority['evidence_score']}). {investigator['possible_reason']}. Awaiting human review.",
            now,
        ),
    )
    return {"action": "created", "case_id": case_id, "stage": "DETECTED"}


# ── Step 7: Insight ───────────────────────────────────────────────────────────
def run_insight(conn: sqlite3.Connection) -> dict:
    """Analyze all open alerts to identify repeated problems by district & reason."""
    rows = conn.execute(
        """
        SELECT h.id, h.district, h.shop_code, h.preferred_language, h.is_elderly,
               f.flagged, f.priority, f.evidence_score, f.reason_category,
               f.possible_reason, f.unknown_months_json, f.scan_status,
               c.stage AS case_stage
        FROM households h
        LEFT JOIN findings f ON f.household_id = h.id
        LEFT JOIN cases c ON c.household_id = h.id
        """
    ).fetchall()

    district_stats: dict[str, dict] = defaultdict(
        lambda: {
            "district": "",
            "total_households": 0,
            "flagged": 0,
            "open_alerts": 0,
            "resolved": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "unknown_data_households": 0,
            "scan_failed": 0,
            "biometric_count": 0,
            "reasons": Counter(),
            "shops": Counter(),
            "avg_score_sum": 0,
        }
    )

    reason_clusters: Counter[str] = Counter()
    shop_clusters: Counter[tuple[str, str]] = Counter()
    total_open = 0

    for r in rows:
        d = r["district"]
        ds = district_stats[d]
        ds["district"] = d
        ds["total_households"] += 1

        if r["scan_status"] == "scan failed":
            ds["scan_failed"] += 1

        unknown_list = json.loads(r["unknown_months_json"] or "[]")
        if unknown_list:
            ds["unknown_data_households"] += 1

        if r["flagged"]:
            ds["flagged"] += 1
            ds["avg_score_sum"] += int(r["evidence_score"] or 0)
            is_resolved = r["case_stage"] == "RESOLUTION VERIFIED"
            if is_resolved:
                ds["resolved"] += 1
            else:
                ds["open_alerts"] += 1
                total_open += 1
                ds["reasons"][r["reason_category"]] += 1
                ds["shops"][r["shop_code"]] += 1
                reason_clusters[r["reason_category"]] += 1
                shop_clusters[(d, r["shop_code"])] += 1
            if r["priority"] == "Critical":
                ds["critical"] += 1
            elif r["priority"] == "High":
                ds["high"] += 1
            elif r["priority"] == "Medium":
                ds["medium"] += 1
            if r["reason_category"] == "biometric_failure":
                ds["biometric_count"] += 1

    districts_list = []
    repeated_problems = []
    for d, ds in sorted(district_stats.items(), key=lambda kv: (-kv[1]["open_alerts"], -kv[1]["flagged"], kv[0])):
        top_reason_cat, top_reason_cnt = (ds["reasons"].most_common(1)[0] if ds["reasons"] else ("none", 0))
        avg_score = round(ds["avg_score_sum"] / ds["flagged"], 1) if ds["flagged"] else 0.0
        entry = {
            "district": d,
            "total_households": ds["total_households"],
            "flagged": ds["flagged"],
            "open_alerts": ds["open_alerts"],
            "resolved": ds["resolved"],
            "critical": ds["critical"],
            "high": ds["high"],
            "medium": ds["medium"],
            "unknown_data_households": ds["unknown_data_households"],
            "scan_failed": ds["scan_failed"],
            "biometric_count": ds["biometric_count"],
            "avg_evidence_score": avg_score,
            "top_reason_category": top_reason_cat,
            "top_reason_label": REASON_LABELS.get(top_reason_cat, REASON_LABELS["none"])["en"],
            "top_reason_count": top_reason_cnt,
            "reason_breakdown": dict(ds["reasons"]),
        }
        districts_list.append(entry)
        if ds["open_alerts"] >= 2 and top_reason_cat != "none":
            repeated_problems.append(
                {
                    "district": d,
                    "reason_category": top_reason_cat,
                    "reason_label": REASON_LABELS.get(top_reason_cat, REASON_LABELS["none"])["en"],
                    "count": top_reason_cnt,
                    "open_alerts": ds["open_alerts"],
                    "summary": (
                        f"{d}: {top_reason_cnt} of {ds['open_alerts']} open alert(s) show "
                        f"{REASON_LABELS.get(top_reason_cat, REASON_LABELS['none'])['en'].lower()}."
                    ),
                }
            )

    repeated_problems.sort(key=lambda x: (-x["count"], -x["open_alerts"]))

    clusters = [
        {
            "reason_category": cat,
            "reason_label": REASON_LABELS.get(cat, REASON_LABELS["none"])["en"],
            "count": cnt,
            "share_pct": round((cnt / total_open) * 100, 1) if total_open else 0.0,
        }
        for cat, cnt in reason_clusters.most_common()
    ]

    shop_hotspots = [
        {"district": dist, "shop_code": shop, "open_alerts": cnt}
        for (dist, shop), cnt in shop_clusters.most_common(8)
        if cnt >= 2
    ]

    return {
        "total_open_alerts": total_open,
        "districts": districts_list,
        "clusters": clusters,
        "repeated_problems": repeated_problems,
        "shop_hotspots": shop_hotspots,
        "generated_at": utc_now_iso(),
    }


# ── Orchestrator ──────────────────────────────────────────────────────────────
def run_full_scan(
    conn: sqlite3.Connection,
    *,
    triggered_by: str,
    actor_role: str = "administrator",
    rules: DetectionRules = DEFAULT_RULES,
    inject_error_household_id: str | None = None,
) -> dict:
    """Execute the full 7-step AEGIS chain across all households without stopping on error."""
    scan_start = time.perf_counter()
    now = utc_now_iso()

    households = [
        dict(r) for r in conn.execute("SELECT * FROM households ORDER BY id ASC").fetchall()
    ]
    all_tx = conn.execute(
        "SELECT * FROM transactions ORDER BY household_id ASC, month ASC"
    ).fetchall()
    tx_by_hh: dict[str, list[dict]] = defaultdict(list)
    for row in all_tx:
        tx_by_hh[row["household_id"]].append(dict(row))

    cur = conn.execute(
        """
        INSERT INTO scans (triggered_by, total_households, flagged_count, cases_created, failed_count, duration_ms, insight_json, created_at)
        VALUES (?, ?, 0, 0, 0, 0, '{}', ?)
        """,
        (triggered_by, len(households), now),
    )
    scan_id = cur.lastrowid

    flagged_count = 0
    cases_created = 0
    failed_count = 0
    failed_households: list[str] = []
    agent_run_rows: list[tuple] = []

    for hh in households:
        hh_id = hh["id"]
        current_step = 1
        current_agent = "Sentinel"
        try:
            if inject_error_household_id and hh_id == inject_error_household_id:
                raise RuntimeError(f"Injected step error for fault-tolerance test on {hh_id}")

            txs = tx_by_hh.get(hh_id, [])

            # Step 1: Sentinel
            t0 = time.perf_counter()
            current_step, current_agent = 1, "Sentinel"
            s_out = run_sentinel(txs)
            agent_run_rows.append(
                (scan_id, 1, "Sentinel", hh_id, "ok", json.dumps(s_out, ensure_ascii=False), None, _ms_since(t0), now)
            )

            # Step 2: Oracle
            t0 = time.perf_counter()
            current_step, current_agent = 2, "Oracle"
            o_out = run_oracle(s_out, rules)
            agent_run_rows.append(
                (scan_id, 2, "Oracle", hh_id, "ok", json.dumps(o_out, ensure_ascii=False), None, _ms_since(t0), now)
            )

            # Step 3: Investigator
            t0 = time.perf_counter()
            current_step, current_agent = 3, "Investigator"
            i_out = run_investigator(hh, txs, s_out, o_out, rules)
            agent_run_rows.append(
                (scan_id, 3, "Investigator", hh_id, "ok", json.dumps(i_out, ensure_ascii=False), None, _ms_since(t0), now)
            )

            # Step 4: Priority
            t0 = time.perf_counter()
            current_step, current_agent = 4, "Priority"
            p_out = run_priority(hh, s_out, o_out, rules)
            agent_run_rows.append(
                (scan_id, 4, "Priority", hh_id, "ok", json.dumps(p_out, ensure_ascii=False), None, _ms_since(t0), now)
            )

            # Step 5: Samvad
            t0 = time.perf_counter()
            current_step, current_agent = 5, "Samvad"
            sv_out = run_samvad(hh, s_out, o_out, i_out)
            agent_run_rows.append(
                (scan_id, 5, "Samvad", hh_id, "ok", json.dumps(sv_out, ensure_ascii=False), None, _ms_since(t0), now)
            )

            # Persist structured finding
            conn.execute(
                """
                INSERT INTO findings (
                    household_id, last_scan_id, scan_status, scan_error,
                    flagged, missed_months, earlier_collection_rate,
                    earlier_collected_count, earlier_known_count, regular_earlier_collection,
                    auth_failures_total, unknown_months_json, possible_reason, reason_category,
                    evidence_json, missing_info_json, score_breakdown_json, evidence_score,
                    priority, explanation, draft_te, draft_hi, draft_en, updated_at
                ) VALUES (?, ?, 'ok', NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(household_id) DO UPDATE SET
                    last_scan_id = excluded.last_scan_id,
                    scan_status = 'ok',
                    scan_error = NULL,
                    flagged = excluded.flagged,
                    missed_months = excluded.missed_months,
                    earlier_collection_rate = excluded.earlier_collection_rate,
                    earlier_collected_count = excluded.earlier_collected_count,
                    earlier_known_count = excluded.earlier_known_count,
                    regular_earlier_collection = excluded.regular_earlier_collection,
                    auth_failures_total = excluded.auth_failures_total,
                    unknown_months_json = excluded.unknown_months_json,
                    possible_reason = excluded.possible_reason,
                    reason_category = excluded.reason_category,
                    evidence_json = excluded.evidence_json,
                    missing_info_json = excluded.missing_info_json,
                    score_breakdown_json = excluded.score_breakdown_json,
                    evidence_score = excluded.evidence_score,
                    priority = excluded.priority,
                    explanation = excluded.explanation,
                    draft_te = excluded.draft_te,
                    draft_hi = excluded.draft_hi,
                    draft_en = excluded.draft_en,
                    updated_at = excluded.updated_at
                """,
                (
                    hh_id,
                    scan_id,
                    1 if o_out["flagged"] else 0,
                    s_out["trailing_missed_months"],
                    s_out["earlier_collection_rate"],
                    s_out["earlier_collected_count"],
                    s_out["earlier_known_count"],
                    1 if o_out["regular_earlier_collection"] else 0,
                    s_out["auth_failures_total"],
                    json.dumps(s_out["unknown_months"]),
                    i_out["possible_reason"],
                    i_out["reason_category"],
                    json.dumps(i_out["evidence"], ensure_ascii=False),
                    json.dumps(i_out["missing_info"], ensure_ascii=False),
                    json.dumps(p_out["score_breakdown"], ensure_ascii=False),
                    p_out["evidence_score"],
                    p_out["priority"],
                    o_out["explanation"],
                    sv_out["draft_te"],
                    sv_out["draft_hi"],
                    sv_out["draft_en"],
                    now,
                ),
            )

            # Step 6: Rescue (idempotent case creation)
            t0 = time.perf_counter()
            current_step, current_agent = 6, "Rescue"
            r_out = run_rescue(conn, hh, o_out, p_out, i_out, now)
            agent_run_rows.append(
                (scan_id, 6, "Rescue", hh_id, "ok", json.dumps(r_out, ensure_ascii=False), None, _ms_since(t0), now)
            )

            if o_out["flagged"]:
                flagged_count += 1
            if r_out["action"] == "created":
                cases_created += 1

        except Exception as exc:
            failed_count += 1
            failed_households.append(hh_id)
            err_text = str(exc)
            agent_run_rows.append(
                (scan_id, current_step, current_agent, hh_id, "scan failed", "{}", err_text, 0, now)
            )
            conn.execute(
                """
                UPDATE findings
                SET last_scan_id = ?, scan_status = 'scan failed', scan_error = ?, updated_at = ?
                WHERE household_id = ?
                """,
                (scan_id, err_text, now, hh_id),
            )

    # Step 7: Insight (runs across all open alerts)
    t0 = time.perf_counter()
    insight = run_insight(conn)
    agent_run_rows.append(
        (
            scan_id,
            7,
            "Insight",
            None,
            "ok",
            json.dumps(
                {
                    "total_open_alerts": insight["total_open_alerts"],
                    "repeated_problems_count": len(insight["repeated_problems"]),
                    "clusters": insight["clusters"],
                },
                ensure_ascii=False,
            ),
            None,
            _ms_since(t0),
            now,
        )
    )

    conn.executemany(
        """
        INSERT INTO agent_runs (scan_id, step_number, agent_name, household_id, status, output_json, error_message, duration_ms, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        agent_run_rows,
    )

    duration_ms = _ms_since(scan_start)
    conn.execute(
        """
        UPDATE scans
        SET flagged_count = ?, cases_created = ?, failed_count = ?, duration_ms = ?, insight_json = ?
        WHERE id = ?
        """,
        (flagged_count, cases_created, failed_count, duration_ms, json.dumps(insight, ensure_ascii=False), scan_id),
    )

    log_audit(
        conn,
        event_type="AEGIS_SCAN_COMPLETED",
        actor_name=triggered_by,
        actor_role=actor_role,
        summary=(
            f"Scan #{scan_id}: {len(households)} households processed, {flagged_count} flagged, "
            f"{cases_created} new case(s) opened, {failed_count} scan failed ({duration_ms} ms)."
        ),
        details={
            "scan_id": scan_id,
            "total_households": len(households),
            "flagged_count": flagged_count,
            "cases_created": cases_created,
            "failed_count": failed_count,
            "failed_households": failed_households,
            "agent_run_logs": len(agent_run_rows),
        },
    )

    return {
        "scan_id": scan_id,
        "triggered_by": triggered_by,
        "total_households": len(households),
        "flagged_count": flagged_count,
        "cases_created": cases_created,
        "failed_count": failed_count,
        "failed_households": failed_households,
        "duration_ms": duration_ms,
        "agent_run_logs": len(agent_run_rows),
        "insight": insight,
        "created_at": now,
    }

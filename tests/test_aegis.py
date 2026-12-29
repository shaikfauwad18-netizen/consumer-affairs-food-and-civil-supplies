"""Automated tests for Missed Ration AEGIS X (rules, agents, RBAC, workflow, persistence)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import database, main
from app.agents import run_full_scan, run_oracle, run_priority, run_sentinel
from app.config import CASE_STAGES
from app.seed import seed_database


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Create an isolated temp SQLite database per test."""
    test_db = tmp_path / "test_aegis.db"
    monkeypatch.setattr(database, "DB_PATH", test_db)
    database.init_db(test_db)
    with database.db_session(test_db) as conn:
        seed_database(conn, total=200)
    with TestClient(main.app) as c:
        yield c


def _login(client: TestClient, account_key: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"account_key": account_key})
    assert res.status_code == 200, res.text
    token = res.json()["token"]
    return {"X-Demo-Token": token}


def test_detection_rules_unit():
    # Single missed month -> NOT flagged
    txs_single = [
        {"month": "2026-07", "status": "collected", "auth_failures": 0},
        {"month": "2026-08", "status": "collected", "auth_failures": 0},
        {"month": "2026-09", "status": "collected", "auth_failures": 0},
        {"month": "2026-10", "status": "collected", "auth_failures": 0},
        {"month": "2026-11", "status": "collected", "auth_failures": 0},
        {"month": "2026-12", "status": "missed", "auth_failures": 0},
    ]
    s = run_sentinel(txs_single)
    o = run_oracle(s)
    assert s["trailing_missed_months"] == 1
    assert o["flagged"] is False

    # Unknown months do NOT count as missed, score = 0
    txs_unk = [
        {"month": "2026-07", "status": "collected", "auth_failures": 0},
        {"month": "2026-08", "status": "collected", "auth_failures": 0},
        {"month": "2026-09", "status": "collected", "auth_failures": 0},
        {"month": "2026-10", "status": "collected", "auth_failures": 0},
        {"month": "2026-11", "status": "unknown", "auth_failures": 0},
        {"month": "2026-12", "status": "unknown", "auth_failures": 0},
    ]
    s_unk = run_sentinel(txs_unk)
    o_unk = run_oracle(s_unk)
    p_unk = run_priority({"is_elderly": 0}, s_unk, o_unk)
    assert s_unk["trailing_missed_months"] == 0
    assert len(s_unk["unknown_months"]) == 2
    assert o_unk["flagged"] is False
    assert p_unk["evidence_score"] == 0
    assert p_unk["priority"] == "Low"

    # Score capped at 90 (3 missed + bio + regular -> raw 95 -> cap 90)
    txs_cap = [
        {"month": "2026-07", "status": "collected", "auth_failures": 0},
        {"month": "2026-08", "status": "collected", "auth_failures": 0},
        {"month": "2026-09", "status": "collected", "auth_failures": 0},
        {"month": "2026-10", "status": "missed", "auth_failures": 2},
        {"month": "2026-11", "status": "missed", "auth_failures": 1},
        {"month": "2026-12", "status": "missed", "auth_failures": 1},
    ]
    s_cap = run_sentinel(txs_cap)
    o_cap = run_oracle(s_cap)
    p_cap = run_priority({"is_elderly": 0}, s_cap, o_cap)
    assert o_cap["flagged"] is True
    assert p_cap["score_breakdown"]["raw_total"] == 95
    assert p_cap["evidence_score"] == 90
    assert p_cap["priority"] == "Critical"


def test_fault_isolation_marks_scan_failed_without_stopping(tmp_path):
    test_db = tmp_path / "fault_test.db"
    database.init_db(test_db)
    with database.db_session(test_db) as conn:
        seed_database(conn, total=200)
        res = run_full_scan(
            conn,
            triggered_by="Test Admin",
            inject_error_household_id="MR1005",
        )
        assert res["total_households"] == 200
        assert res["failed_count"] == 1
        assert res["failed_households"] == ["MR1005"]
        assert res["flagged_count"] > 0

        row = conn.execute(
            "SELECT scan_status, scan_error FROM findings WHERE household_id = 'MR1005'"
        ).fetchone()
        assert row["scan_status"] == "scan failed"
        assert "Injected step error" in row["scan_error"]

        mr1008 = conn.execute(
            "SELECT scan_status, flagged, priority, evidence_score FROM findings WHERE household_id = 'MR1008'"
        ).fetchone()
        assert mr1008["scan_status"] == "ok"
        assert mr1008["flagged"] == 1
        assert mr1008["priority"] == "High"
        assert mr1008["evidence_score"] == 85


def test_full_judge_acceptance_scenario(client: TestClient):
    # Pre-scan state: 200 households, 0 alerts, 0 cases
    admin_h = _login(client, "admin")
    dash0 = client.get("/api/dashboard", headers=admin_h).json()
    assert dash0["counts"]["total_households"] == 200
    assert dash0["counts"]["flagged_alerts"] == 0
    assert dash0["counts"]["total_cases"] == 0

    # 1. Admin runs scan
    scan1 = client.post("/api/scan", headers=admin_h)
    assert scan1.status_code == 200, scan1.text
    s1 = scan1.json()
    assert s1["total_households"] == 200
    assert s1["flagged_count"] > 20
    assert s1["cases_created"] == s1["flagged_count"]
    assert s1["failed_count"] == 0
    assert s1["agent_run_logs"] == 200 * 6 + 1  # 6 per household + 1 Insight

    # Verify idempotency: second scan creates NO duplicate cases
    scan2 = client.post("/api/scan", headers=admin_h).json()
    assert scan2["cases_created"] == 0
    assert scan2["flagged_count"] == s1["flagged_count"]

    # 2. Check MR1008 exact PRD expectations
    mr = client.get("/api/households/MR1008", headers=admin_h)
    assert mr.status_code == 200
    mr_data = mr.json()
    assert mr_data["household"]["name"] == "Lakshmi Devi"
    assert mr_data["household"]["district"] == "Visakhapatnam"
    assert mr_data["household"]["preferred_language"] == "te"
    assert mr_data["finding"]["flagged"] is True
    assert mr_data["finding"]["priority"] == "High"
    assert mr_data["finding"]["evidence_score"] == 85
    assert "possible" in mr_data["finding"]["possible_reason"].lower()
    assert len(mr_data["finding"]["evidence"]) >= 2
    assert len(mr_data["finding"]["missing_info"]) >= 1
    assert mr_data["case"]["stage"] == "DETECTED"
    assert len(mr_data["eight_stage_timeline"]) == 8

    # Verify unknown data household MR1015 (1 missed + 1 unknown) & MR1022 (2 unknown) are NOT flagged
    for unk_id in ("MR1015", "MR1022"):
        unk = client.get(f"/api/households/{unk_id}", headers=admin_h).json()
        assert unk["finding"]["flagged"] is False
        assert len(unk["finding"]["unknown_months"]) >= 1
        assert unk["case"] is None

    # Verify admin CANNOT approve messages or advance cases (agent/admin boundary)
    assert client.post(
        "/api/households/MR1008/message",
        headers=admin_h,
        json={"language": "te", "body": "Admin attempt draft message"},
    ).status_code == 403
    assert client.post(
        "/api/households/MR1008/advance",
        headers=admin_h,
        json={"remark": "Admin attempt advance"},
    ).status_code == 403

    # 4. Officer signs in and approves Telugu draft (recorded as SIMULATED)
    officer_h = _login(client, "officer")
    te_draft = mr_data["finding"]["drafts"]["te"]
    assert te_draft
    msg_res = client.post(
        "/api/households/MR1008/message",
        headers=officer_h,
        json={"language": "te", "body": te_draft},
    )
    assert msg_res.status_code == 200
    assert msg_res.json()["status"] == "SIMULATED"

    # Officer feedback persisted to DB (R7)
    fb_res = client.post(
        "/api/households/MR1008/feedback",
        headers=officer_h,
        json={"verdict": "valid", "comment": "Confirmed repeated fingerprint failures at FPS-VSP-042."},
    )
    assert fb_res.status_code == 200
    fb_list = client.get("/api/feedback", headers=officer_h).json()
    assert fb_list["stats"]["valid"] == 1
    assert fb_list["stats"]["valid_rate_pct"] == 100.0

    # 5. Strict linear case advancement (cannot skip stages, needs remark & officer name)
    # Try skipping DETECTED -> ASSIGNED
    skip_res = client.post(
        "/api/households/MR1008/advance",
        headers=officer_h,
        json={"target_stage": "ASSIGNED", "officer_name": "Ramesh Kumar", "remark": "Skipping"},
    )
    assert skip_res.status_code == 400

    # DETECTED -> PENDING REVIEW
    assert client.post(
        "/api/households/MR1008/advance",
        headers=officer_h,
        json={"remark": "Reviewed evidence and data gaps."},
    ).json()["stage"] == "PENDING REVIEW"

    # PENDING REVIEW -> ASSIGNED without officer name must fail
    no_off = client.post(
        "/api/households/MR1008/advance",
        headers=officer_h,
        json={"remark": "Assigning case."},
    )
    assert no_off.status_code == 400

    # Complete remaining stages strictly
    for expected in CASE_STAGES[2:]:
        r = client.post(
            "/api/households/MR1008/advance",
            headers=officer_h,
            json={"officer_name": "Ramesh Kumar", "remark": f"Completed step to {expected}."},
        )
        assert r.status_code == 200, r.text
        assert r.json()["stage"] == expected

    # 6. Dashboard counts reflect verified resolution and feedback
    dash_after = client.get("/api/dashboard", headers=admin_h).json()
    assert dash_after["counts"]["verified_resolutions"] == 1
    assert dash_after["counts"]["simulated_messages"] == 1
    assert dash_after["feedback_stats"]["valid"] == 1

    # District filter works
    vsp_dash = client.get("/api/dashboard?district=Visakhapatnam", headers=admin_h).json()
    assert vsp_dash["counts"]["total_households"] < 200
    assert vsp_dash["counts"]["verified_resolutions"] == 1

    # Insights & CSV export work (R12)
    ins = client.get("/api/insights", headers=admin_h)
    assert ins.status_code == 200
    assert len(ins.json()["districts"]) == 10
    csv_res = client.get("/api/insights/export", headers=admin_h)
    assert csv_res.status_code == 200
    assert "Visakhapatnam" in csv_res.text

    # 7. Demo reset restores starting state
    reset_res = client.post("/api/reset", headers=admin_h)
    assert reset_res.status_code == 200
    dash_reset = client.get("/api/dashboard", headers=admin_h).json()
    assert dash_reset["counts"]["total_households"] == 200
    assert dash_reset["counts"]["flagged_alerts"] == 0
    assert dash_reset["counts"]["total_cases"] == 0
    assert dash_reset["counts"]["verified_resolutions"] == 0
    assert dash_reset["feedback_stats"]["total"] == 0


def test_beneficiary_isolation_and_translations(client: TestClient):
    bene_h = _login(client, "beneficiary_mr1008")

    # Beneficiary strictly blocked from staff endpoints and other households
    assert client.get("/api/dashboard", headers=bene_h).status_code == 403
    assert client.get("/api/households", headers=bene_h).status_code == 403
    assert client.get("/api/households/MR1003", headers=bene_h).status_code == 403
    assert client.post("/api/scan", headers=bene_h).status_code == 403
    assert client.post("/api/reset", headers=bene_h).status_code == 403

    # Full translations across te, hi, en
    for lang in ("te", "hi", "en"):
        res = client.get(f"/api/beneficiary/me?lang={lang}", headers=bene_h)
        assert res.status_code == 200
        body = res.json()
        assert body["household"]["id"] == "MR1008"
        assert body["language"] == lang
        assert body["labels"]["portal_title"]
        assert body["labels"]["help_submit"]

    # Submit help request
    hr = client.post(
        "/api/beneficiary/help-request",
        headers=bene_h,
        json={"language": "te", "category": "biometric", "message": "Fingerprint failed twice."},
    )
    assert hr.status_code == 200
    assert hr.json()["household_id"] == "MR1008"

    # Confirm it appears on own portal
    after = client.get("/api/beneficiary/me", headers=bene_h).json()
    assert len(after["help_requests"]) == 1


def test_sarvam_stt_status_and_transcribe(client: TestClient, monkeypatch):
    from app import stt

    # Status never leaks API key value
    fake_key = "sk_test_super_secret_12345"
    monkeypatch.setenv("SERVAM_API_KEY", fake_key)
    officer_h = _login(client, "officer")
    status_res = client.get("/api/stt/status", headers=officer_h)
    assert status_res.status_code == 200
    body = status_res.json()
    assert body["configured"] is True
    assert body["provider"] == "Sarvam AI"
    assert body["env_var_detected"] == "SERVAM_API_KEY"
    assert fake_key not in status_res.text

    # Unauthenticated blocked
    assert client.post(
        "/api/stt/transcribe",
        files={"file": ("clip.wav", b"RIFFDATA", "audio/wav")},
        data={"language": "te"},
    ).status_code == 401

    # Beneficiary blocked from another household
    bene_h = _login(client, "beneficiary_mr1008")
    assert client.post(
        "/api/stt/transcribe",
        headers=bene_h,
        files={"file": ("clip.wav", b"RIFFDATA", "audio/wav")},
        data={"language": "te", "household_id": "MR1003"},
    ).status_code == 403

    # Empty audio rejected
    assert client.post(
        "/api/stt/transcribe",
        headers=officer_h,
        files={"file": ("empty.wav", b"", "audio/wav")},
        data={"language": "te"},
    ).status_code == 400

    # Mock Sarvam HTTP response and verify exact headers/payload/audit log
    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "transcript": "వేలిముద్ర రెండు సార్లు పనిచేయలేదు",
                "language_code": "te-IN",
                "request_id": "req-sarvam-demo-01",
            }

    class FakeAsyncClient:
        def __init__(self, timeout=45.0):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, data=None, files=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["data"] = data
            captured["files"] = files
            return FakeResponse()

    monkeypatch.setattr(stt.httpx, "AsyncClient", FakeAsyncClient)

    ok_res = client.post(
        "/api/stt/transcribe",
        headers=officer_h,
        files={"file": ("voice.webm", b"FAKEAUDIOBYTES", "audio/webm;codecs=opus")},
        data={"language": "te", "mode": "transcribe", "household_id": "MR1008"},
    )
    assert ok_res.status_code == 200, ok_res.text
    tr = ok_res.json()
    assert tr["transcript"] == "వేలిముద్ర రెండు సార్లు పనిచేయలేదు"
    assert tr["detected_language_code"] == "te-IN"
    assert tr["human_review_required"] is True
    assert captured["url"] == "https://api.sarvam.ai/speech-to-text"
    assert captured["headers"]["api-subscription-key"] == fake_key
    assert captured["data"]["language_code"] == "te-IN"
    assert captured["files"]["file"][2] == "audio/webm"  # codecs parameter stripped

    # Audit event logged
    audit = client.get("/api/audit?event_type=SPEECH_TRANSCRIBED", headers=officer_h).json()
    assert len(audit["events"]) == 1
    assert audit["events"][0]["household_id"] == "MR1008"

    # Missing key returns clean 503
    monkeypatch.delenv("SERVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    miss_res = client.post(
        "/api/stt/transcribe",
        headers=officer_h,
        files={"file": ("clip.wav", b"RIFFDATA", "audio/wav")},
        data={"language": "en"},
    )
    assert miss_res.status_code == 503


def test_voice_agent_classify_and_speech_to_speech(client: TestClient, monkeypatch):
    from app import voice_agent

    # Multilingual classification checks
    assert voice_agent.classify_problem("నా వేలిముద్ర రెండు సార్లు పనిచేయలేదు", "te")["category"] == "biometric"
    assert voice_agent.classify_problem("मेरी राशन दुकान बंद है और स्टॉक नहीं है", "hi")["category"] == "shop_closed"
    assert voice_agent.classify_problem("I am elderly and cannot walk far to the shop", "en")["category"] == "mobility"
    assert voice_agent.classify_problem("Moved to another city for work, portability?", "en")["category"] == "portability"
    assert voice_agent.classify_problem("షాప్‌లో ఈ-పాస్ మెషీన్ ఆఫ్‌లైన్ ఉంది", "te")["category"] == "epos_fault"

    fake_key = "sk_test_voice_secret_98765"
    monkeypatch.setenv("SERVAM_API_KEY", fake_key)

    bene_h = _login(client, "beneficiary_mr1008")
    st_res = client.get("/api/voice-agent/status", headers=bene_h)
    assert st_res.status_code == 200
    assert st_res.json()["configured"] is True
    assert fake_key not in st_res.text

    # Beneficiary strictly isolated from other households
    assert client.post(
        "/api/voice-agent/turn",
        headers=bene_h,
        data={"text": "status", "language": "te", "household_id": "MR1003"},
    ).status_code == 403

    # Mock STT, LLM, and TTS end-to-end
    async def fake_stt(**_kwargs):
        return {
            "transcript": "నా వేలిముద్ర పనిచేయలేదు",
            "detected_language_code": "te-IN",
            "duration_ms": 120,
        }

    async def fake_llm(**_kwargs):
        return "దయచేసి ఆందోళన పడకండి లక్ష్మీ దేవి గారు, ఐరిస్ స్కాన్ లేదా ఓటీపీ కోసం అధికారిని అడగండి.", 180, None

    async def fake_tts(text, language="en"):
        return {
            "audio_base64": "UklGRgAAAABXQVZF",
            "audio_mime": "audio/wav",
            "tts_model": "bulbul:v3",
            "tts_speaker": "shubh",
            "tts_language_code": f"{language}-IN",
            "tts_ms": 150,
            "tts_error": None,
        }

    monkeypatch.setattr(voice_agent, "transcribe_audio", fake_stt)
    monkeypatch.setattr(voice_agent, "polish_reply_with_sarvam_llm", fake_llm)
    monkeypatch.setattr(voice_agent, "synthesize_speech_sarvam", fake_tts)
    monkeypatch.setattr(main, "synthesize_speech_sarvam", fake_tts)

    turn_res = client.post(
        "/api/voice-agent/turn",
        headers=bene_h,
        files={"file": ("voice.webm", b"FAKEAUDIO", "audio/webm")},
        data={"language": "auto", "auto_speak": "true", "use_llm": "true"},
    )
    assert turn_res.status_code == 200, turn_res.text
    body = turn_res.json()
    assert body["user_transcript"] == "నా వేలిముద్ర పనిచేయలేదు"
    assert body["language"] == "te"
    assert body["language_code"] == "te-IN"
    assert body["category"] == "biometric"
    assert body["help_request_category"] == "biometric"
    assert body["reply_source"] == "sarvam_llm"
    assert len(body["solution_steps"]) >= 3
    assert body["audio_base64"] == "UklGRgAAAABXQVZF"
    assert body["audio_mime"] == "audio/wav"

    # LLM fallback to rule-based reply still delivers localized text + TTS
    async def failing_llm(**_kwargs):
        return None, 50, "timeout"

    monkeypatch.setattr(voice_agent, "polish_reply_with_sarvam_llm", failing_llm)
    fb_res = client.post(
        "/api/voice-agent/turn",
        headers=bene_h,
        data={"text": "मेरी राशन दुकान बंद है", "language": "hi", "auto_speak": "true", "use_llm": "true"},
    )
    assert fb_res.status_code == 200
    fb = fb_res.json()
    assert fb["category"] == "shop_closed"
    assert fb["language"] == "hi"
    assert fb["reply_source"] == "rule_based"
    assert fb["audio_base64"] == "UklGRgAAAABXQVZF"

    # Standalone TTS replay endpoint
    tts_res = client.post(
        "/api/voice-agent/tts",
        headers=bene_h,
        json={"text": "Hello Lakshmi Devi", "language": "en"},
    )
    assert tts_res.status_code == 200
    assert tts_res.json()["audio_base64"] == "UklGRgAAAABXQVZF"

    # Audit log captures voice agent turns
    officer_h = _login(client, "officer")
    audit = client.get("/api/audit?event_type=VOICE_AGENT_TURN", headers=officer_h).json()
    assert len(audit["events"]) == 2



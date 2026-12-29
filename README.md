# Missed Ration AEGIS X

**Detect the gap. Understand the barrier. Restore access.**  
*Theme: Consumer Affairs, Food & Civil Supplies · Hackathon Prototype (29 December 2026)*

## Safety & Prototype Notice
- **Synthetic data only:** All 200 households, names, shop codes, and transactions are fictional.
- **Demo tokens only:** Login is a role switcher for the hackathon demo — not production authentication.
- **Simulated messages only:** Outreach drafts in Telugu, Hindi, and English are saved as `SIMULATED` and never sent.
- **No fraud or eligibility decisions:** A missed collection is never treated as fraud or proof of denial. Evidence score (capped at 90) is **not a probability**.
- **Native speaker review:** Telugu and Hindi UI and outreach text require review by native speakers before pilot use.

## Quick Start (Windows)

```powershell
# Double-click run.bat, or run:
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

Then open **http://127.0.0.1:8000**.

## Sarvam AI Speech-to-Speech Voice Agent & STT
Configure `SERVAM_API_KEY` in `.env` (matching `.env.example`; `SARVAM_API_KEY` is also supported as a fallback). Optional overrides: `SARVAM_STT_MODEL=saaras:v4`, `SARVAM_LLM_MODEL=sarvam-105b-conversations`, `SARVAM_TTS_MODEL=bulbul:v3`, `SARVAM_TTS_SPEAKER=shubh`.

- **Speech-to-Speech Voice Agent:** `GET /api/voice-agent/status`, `POST /api/voice-agent/turn`, `POST /api/voice-agent/tts`
  - Works in **Telugu (`te-IN`)**, **Hindi (`hi-IN`)**, **English (`en-IN`)**, and **Auto-detect**.
  - Supports **Live Call (auto-listen)** mode with animated voice orb, barge-in interruption, audio upload, and typed fallback.
  - Classifies the problem category (`biometric`, `epos_fault`, `mobility`, `shop_closed`, `portability`, `status_check`, `other`), returns grounded **text + solution steps**, and speaks back via **Sarvam Bulbul TTS** (with browser Web Speech API fallback).
  - Available in both the **Beneficiary Portal** (own household only + one-click *Submit as Help Request*) and the **Staff `Voice Agent (Live)` tab**.
- **Voice Dictation (STT):** `GET /api/stt/status` and `POST /api/stt/transcribe` (Beneficiary Ask for Help, Officer Action Remark, Samvad Draft Message, and Alert Feedback Comment).
- **Safety boundary:** Voice AI only guides, classifies, and drafts text for human review; it never decides eligibility, fraud, priority, or suspends benefits.

## Automated Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

## 5-Minute Judge Demo Walkthrough

1. Sign in as **Administrator** (`Ananya Rao`).
2. Click **`Run AEGIS scan`** — runs the full 7-step chain (`Sentinel → Oracle → Investigator → Priority → Samvad → Rescue → Insight`) over all 200 households and logs every step.
3. Open **MR1008** (*Lakshmi Devi*, Visakhapatnam, Telugu) — verify it is **Flagged**, **High** priority, **Evidence score 85/90**, with supporting evidence, unknown data gaps, and the **8-stage MR1008 timeline**.
4. Also inspect **MR1015** / **MR1022** to verify **unknown data is NOT counted as missed**.
5. Switch to **Food Supply Officer** (`Ramesh Kumar`), edit/preview the Telugu draft in the **live phone mockup**, and click **Approve & Record** (saved as `SIMULATED`).
6. Submit **Officer Alert Feedback** (stored in `alert_feedback` table for evaluation).
7. Advance MR1008 strictly stage-by-stage (`DETECTED → PENDING REVIEW → ASSIGNED → BENEFICIARY CONTACTED → ASSISTANCE INITIATED → RESOLUTION VERIFIED`) with required remarks and officer name.
8. Check **Dashboard** counts, **Insights & Report** (clusters + CSV export), **Agent Run Log**, and **Audit Log**. Refresh to verify persistence in SQLite.
9. Switch to **Beneficiary (MR1008)** to view own household only with full **Telugu / Hindi / English** translations and submit a help request.
10. Switch back to **Administrator**, re-run scan to confirm **zero duplicate cases**, then click **Reset Demo** to restore the clean starting state.

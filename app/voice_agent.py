"""Simultaneous Speech-to-Speech Voice Agent powered by Sarvam AI.

Pipeline per turn:
  1. STT (Sarvam saaras:v4)      — audio -> transcript + detected language
  2. Problem Classifier         — detects ration barrier category (te / hi / en / code-mix)
  3. Grounded Solution Engine   — builds household-aware actionable steps (rule-based)
  4. Conversational Reply (LLM) — optional Sarvam V2 chat completion (sarvam-105b-conversations)
                                  with seamless fallback to rule-based reply
  5. TTS (Sarvam bulbul:v3)     — reply text -> base64 WAV audio (te-IN / hi-IN / en-IN)

PRD safety boundary:
  - Never decides eligibility, fraud, benefit suspension, or alert priority.
  - Missed collections are never treated as fraud or proof of denial.
  - Telugu and Hindi replies should be reviewed by native speakers before pilot use.
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx

from app.stt import DEFAULT_STT_MODEL, STTError, _resolve_api_key, transcribe_audio

SARVAM_CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"

DEFAULT_LLM_MODEL = "sarvam-105b-conversations"
DEFAULT_TTS_MODEL = "bulbul:v3"
DEFAULT_TTS_SPEAKER = "shubh"

APP_TO_BCP47 = {"te": "te-IN", "hi": "hi-IN", "en": "en-IN"}
BCP47_TO_APP = {
    "te-in": "te",
    "te": "te",
    "hi-in": "hi",
    "hi": "hi",
    "en-in": "en",
    "en": "en",
}

# Maps voice agent categories -> help_requests table enum values
TO_HELP_REQUEST_CATEGORY = {
    "biometric": "biometric",
    "mobility": "mobility",
    "shop_closed": "shop_closed",
    "epos_fault": "shop_closed",
    "portability": "portability",
    "status_check": "other",
    "other": "other",
}

CATEGORY_LABELS = {
    "biometric": {
        "en": "Biometric / Fingerprint Issue",
        "te": "బయోమెట్రిక్ / వేలిముద్ర సమస్య",
        "hi": "बायोमेट्रिक / फिंगरप्रिंट समस्या",
    },
    "mobility": {
        "en": "Mobility / Shop Access Barrier",
        "te": "దుకాణానికి చేరుకోవడంలో / ప్రయాణంలో ఇబ్బంది",
        "hi": "दुकान तक पहुँचने / आवागमन में कठिनाई",
    },
    "shop_closed": {
        "en": "Shop Closed / Stock Gap",
        "te": "షాప్ మూసివేత / సరుకుల కొరత",
        "hi": "दुकान बंद / स्टॉक की कमी",
    },
    "epos_fault": {
        "en": "ePoS Terminal / Network Fault",
        "te": "ఈ-పాస్ (ePoS) యంత్రం / నెట్‌వర్క్ సమస్య",
        "hi": "ePoS मशीन / नेटवर्क समस्या",
    },
    "portability": {
        "en": "Migration / Alternate Shop (Portability)",
        "te": "తాత్కాలిక వలస / వేరే షాపు సేకరణ (పోర్టబిలిటీ)",
        "hi": "अस्थायी प्रवास / अन्य दुकान से राशन (पोर्टेबिलिटी)",
    },
    "status_check": {
        "en": "Collection Status / Record Verification",
        "te": "రేషన్ సేకరణ స్థితి / రికార్డు పరిశీలన",
        "hi": "राशन संग्रह स्थिति / रिकॉर्ड जांच",
    },
    "other": {
        "en": "General Ration Support",
        "te": "సాధారణ రేషన్ సహాయ అభ్యర్థన",
        "hi": "सामान्य राशन सहायता अनुरोध",
    },
}

# Multilingual keywords (English, Telugu, Hindi + common transliterations)
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "biometric": [
        "biometric", "fingerprint", "thumb", "finger print", "iris", "otp", "auth", "authentication",
        "mismatch", "scan failed", "ekyc", "aadhaar", "aadhar", "velimudra", "thumbprint",
        "వేలిముద్ర", "బయోమెట్రిక్", "ధృవీకరణ", "మ్యాచ్ కాలేదు", "ఆధార్", "ఐరిస్", "వేలు", "ఓటీపీ",
        "फिंगरप्रिंट", "बायोमेट्रिक", "अंगूठा", "उंगली", "आधार", "ओटीपी", "प्रमाणीकरण", "मशीन में नहीं आया",
    ],
    "epos_fault": [
        "epos", "e-pos", "machine", "terminal", "network", "server", "offline", "internet",
        "signal", "sync", "device", "scanner", "power cut", "technical",
        "ఈ-పాస్", "ఈపాస్", "మెషీన్", "యంత్రం", "నెట్‌వర్క్", "సర్వర్", "ఆఫ్‌లైన్", "సిగ్నల్", "ఇంటర్నెట్", "కరెంట్",
        "ई-पॉस", "मशीन", "नेटवर्क", "सर्वर", "ऑफलाइन", "इंटरनेट", "सिग्नल", "खराब", "बिजली",
    ],
    "mobility": [
        "mobility", "walk", "elderly", "senior", "old", "disabled", "disability", "bedridden",
        "wheelchair", "sick", "hospital", "far", "distance", "transport", "home delivery", "doorstep",
        "cannot go", "unable to visit", "leg", "pain", "alone",
        "నడవలేను", "నడవడం", "వృద్ధ", "పెద్దవారు", "దూరం", "రాలేను", "వెళ్ళలేను", "జబ్బు", "ఆస్పత్రి",
        "అనారోగ్యం", "ఇంటి వద్ద", "దివ్యాంగ", "ఒంటరిగా", "ప్రయాణం",
        "चल नहीं", "बुजुर्ग", "वृद्ध", "बीमार", "अस्पताल", "दूर", "दूरी", "दिव्यांग", "घर पर", "आ नहीं", "जा नहीं", "अकेले",
    ],
    "shop_closed": [
        "closed", "shut", "stock", "out of stock", "empty", "no rice", "no ration", "dealer",
        "timing", "hours", "not open", "shortage", "finished", "refused",
        "మూసి", "మూత", "తెరవలేదు", "స్టాక్", "సరుకులు లేవు", "బియ్యం లేవు", "డీలర్", "అయిపోయింది", "సమయం", "షాప్ బంద్",
        "बंद", "खुला नहीं", "स्टॉक", "राशन नहीं", "चावल नहीं", "अनाज नहीं", "खत्म", "डीलर", "दुकान बंद", "कमी",
    ],
    "portability": [
        "migration", "migrated", "moved", "shifted", "relocated", "another shop", "other shop",
        "different shop", "portability", "onorc", "out of town", "work", "village", "city", "traveling",
        "వలస", "వేరే షాపు", "వేరే దుకాణం", "మారాము", "వేరే ఊరు", "పని కోసం", "పోర్టబిలిటీ", "బయట ఉన్నాము",
        "प्रवास", "पलायन", "अन्य दुकान", "दूसरी दुकान", "बाहर", "शिफ्ट", "चले गए", "दूसरे शहर", "काम के लिए", "पोर्टेबिलिटी",
    ],
    "status_check": [
        "status", "check", "history", "missed", "case", "officer", "update", "record",
        "unknown", "pending", "entitlement", "suspend", "cancel", "when will", "why",
        "స్థితి", "రికార్డు", "మిస్", "కేసు", "అధికారి", "అప్‌డేట్", "తెలుసుకోవాలి", "ఎందుకు", "రద్దు", "అర్హత",
        "स्थिति", "रिकॉर्ड", "चेक", "छूट", "केस", "अधिकारी", "अपडेट", "क्यों", "रद्द", "पात्रता", "बंद हो गया",
    ],
}

DISCLAIMERS = {
    "en": "AI voice assistant guidance only (synthetic demo). Your entitlement is never changed or suspended automatically. A Food Supply Officer makes every final decision.",
    "te": "ఇది AI వాయిస్ సహాయక మార్గదర్శనం మాత్రమే (నమూనా డెమో). మీ రేషన్ అర్హత రద్దు చేయబడదు. తుది నిర్ణయం ఫుడ్ సప్లై అధికారిదే.",
    "hi": "यह केवल AI वॉइस सहायक मार्गदर्शन है (सिम्युलेटेड डेमो)। आपकी पात्रता स्वतः निलंबित या बदली नहीं जाती। अंतिम निर्णय खाद्य आपूर्ति अधिकारी लेते हैं।",
}


def get_voice_agent_status() -> dict:
    """Return non-sensitive status for STT, LLM, and TTS components."""
    key, env_name = _resolve_api_key()
    return {
        "provider": "Sarvam AI",
        "configured": bool(key),
        "env_var_detected": env_name,
        "stt_model": os.getenv("SARVAM_STT_MODEL", DEFAULT_STT_MODEL).strip() or DEFAULT_STT_MODEL,
        "llm_model": os.getenv("SARVAM_LLM_MODEL", DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL,
        "tts_model": os.getenv("SARVAM_TTS_MODEL", DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL,
        "tts_speaker": os.getenv("SARVAM_TTS_SPEAKER", DEFAULT_TTS_SPEAKER).strip() or DEFAULT_TTS_SPEAKER,
        "languages": ["te", "hi", "en"],
        "browser_tts_fallback": True,
    }


def detect_script_language(text: str) -> str | None:
    """Lightweight script detector for Telugu / Devanagari / Latin fallback."""
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    if re.search(r"[A-Za-z]", text):
        return "en"
    return None


def classify_problem(text: str, lang: str = "en") -> dict:
    """Rule-based multilingual classifier mapping user speech/text to ration barrier category."""
    low = (text or "").lower().strip()
    scores: dict[str, int] = {}
    matched: dict[str, list[str]] = {}

    for cat, keywords in CATEGORY_KEYWORDS.items():
        hits = []
        for kw in keywords:
            if kw.lower() in low:
                hits.append(kw)
        if hits:
            scores[cat] = len(hits)
            matched[cat] = hits[:5]

    if scores:
        # Prioritize concrete barrier categories over generic status_check on tie
        order = ["biometric", "epos_fault", "mobility", "shop_closed", "portability", "status_check"]
        best = max(order, key=lambda c: (scores.get(c, 0), 1 if c != "status_check" else 0))
        conf = min(0.95, 0.55 + 0.12 * scores[best])
    else:
        best = "other"
        conf = 0.35

    return {
        "category": best,
        "help_request_category": TO_HELP_REQUEST_CATEGORY[best],
        "confidence": round(conf, 2),
        "category_label": CATEGORY_LABELS[best].get(lang, CATEGORY_LABELS[best]["en"]),
        "category_labels": CATEGORY_LABELS[best],
        "matched_keywords": matched.get(best, []),
    }


def _household_line(ctx: dict | None, lang: str) -> str:
    if not ctx:
        return ""
    hh_id = ctx.get("id", "")
    shop = ctx.get("shop_code", "")
    missed = int(ctx.get("missed_months") or 0)
    stage = ctx.get("case_stage") or ""
    officer = ctx.get("assigned_officer") or ""

    if lang == "te":
        parts = [f"మీ కుటుంబ ఐడి {hh_id} (రేషన్ షాప్: {shop})."]
        if missed > 0:
            parts.append(f"రికార్డుల ప్రకారం {missed} నెలల సేకరణ నమోదు కాలేదు, కానీ మీ అర్హత సురక్షితంగా ఉంది.")
        if stage:
            parts.append(f"ప్రస్తుత సహాయ కేసు దశ: {stage}.")
        if officer:
            parts.append(f"నియమించిన అధికారి: {officer}.")
        return " ".join(parts)

    if lang == "hi":
        parts = [f"आपकी परिवार आईडी {hh_id} (राशन दुकान: {shop}) है।"]
        if missed > 0:
            parts.append(f"रिकॉर्ड में {missed} महीने का संग्रह दर्ज नहीं है, लेकिन आपकी पात्रता पूरी तरह सुरक्षित है।")
        if stage:
            parts.append(f"वर्तमान सहायता केस चरण: {stage}।")
        if officer:
            parts.append(f"नियुक्त अधिकारी: {officer}।")
        return " ".join(parts)

    parts = [f"For household {hh_id} at shop {shop},"]
    if missed > 0:
        parts.append(f"records show {missed} missed month(s), and your entitlement remains safe.")
    else:
        parts.append("your entitlement remains active.")
    if stage:
        parts.append(f"Your support case is at stage {stage}.")
    if officer:
        parts.append(f"Assigned officer: {officer}.")
    return " ".join(parts)


def build_solution_pack(category: str, lang: str, ctx: dict | None = None) -> dict:
    """Return grounded, empathetic spoken reply and actionable solution steps in te/hi/en."""
    hh_note = _household_line(ctx, lang)
    shop = (ctx or {}).get("shop_code", "your assigned shop")

    packs: dict[str, dict[str, dict]] = {
        "biometric": {
            "en": {
                "reply": (
                    f"I understand you are facing a fingerprint or biometric problem. {hh_note} "
                    "Please do not worry—your ration benefit has not been cancelled. You can request "
                    "alternative verification such as iris scan, OTP, or a registered nominee through your Food Supply Officer."
                ),
                "steps": [
                    f"Ask the dealer at {shop} to try iris scan or registered mobile OTP fallback if available.",
                    "If repeated fingerprint mismatch persists, request eKYC / biometric update assistance via your Mandal/Ward Secretariat.",
                    "Use the 'Submit as Help Request' button below so your Food Supply Officer initiates assisted verification.",
                    "An authorized family nominee option may be checked with your Food Supply Officer.",
                ],
            },
            "te": {
                "reply": (
                    f"మీరు వేలిముద్ర లేదా బయోమెట్రిక్ సమస్యను ఎదుర్కొంటున్నారని అర్థమైంది. {hh_note} "
                    "దయచేసి ఆందోళన పడకండి—మీ రేషన్ అర్హత రద్దు కాలేదు. మీ ఫుడ్ సప్లై అధికారి ద్వారా ఐరిస్ స్కాన్, "
                    "ఓటీపీ లేదా నామినీ వంటి ప్రత్యామ్నాయ ధృవీకరణ సహాయం పొందవచ్చు."
                ),
                "steps": [
                    f"{shop} వద్ద ఐరిస్ స్కాన్ లేదా రిజిస్టర్డ్ మొబైల్ ఓటీపీ ప్రత్యామ్నాయ పద్ధతిని ప్రయత్నించండి.",
                    "వేలిముద్ర సమస్య కొనసాగితే మండల లేదా వార్డు సచివాలయంలో బయోమెట్రిక్ అప్‌డేట్ కోసం అడగండి.",
                    "కింద ఉన్న 'సహాయ అభ్యర్థనగా పంపండి' బటన్‌ను నొక్కి అధికారి సహాయం కోరండి.",
                    "కుటుంబంలోని ఇతర సభ్యుల/నామినీ ద్వారా సేకరణ అవకాశం గురించి అధికారిని సంప్రదించండి.",
                ],
            },
            "hi": {
                "reply": (
                    f"मैं समझ गया कि आपको फिंगरप्रिंट या बायोमेट्रिक समस्या आ रही है। {hh_note} "
                    "चिंता न करें—आपका राशन लाभ रद्द नहीं हुआ है। आप खाद्य आपूर्ति अधिकारी के माध्यम से आईरिस स्कैन, "
                    "ओटीपी या नामित सदस्य (नॉमिनी) जैसी वैकल्पिक सत्यापन सुविधा मांग सकते हैं।"
                ),
                "steps": [
                    f"दुकान {shop} पर आईरिस स्कैन या पंजीकृत मोबाइल ओटीपी विकल्प का प्रयास करें।",
                    "समस्या लगातार रहने पर अपने मंडल/वार्ड सचिवालय में बायोमेट्रिक अपडेट के लिए अनुरोध करें।",
                    "नीचे 'सहायता अनुरोध के रूप में भेजें' दबाएं ताकि खाद्य आपूर्ति अधिकारी सत्यापन में मदद करें।",
                    "परिवार के किसी अधिकृत नॉमिनी द्वारा राशन संग्रह के विकल्प की जानकारी अधिकारी से लें।",
                ],
            },
        },
        "mobility": {
            "en": {
                "reply": (
                    f"I understand it is difficult to travel to the ration shop right now. {hh_note} "
                    "Your Food Supply Officer can arrange caregiver, authorized nominee, or doorstep assistance where eligible."
                ),
                "steps": [
                    "Submit this request as a Mobility / Shop Access help request so your officer flags accessibility support.",
                    "Ask about nominating a trusted adult family member or caregiver for collection.",
                    "Request information on doorstep or mobile distribution support available in your mandal.",
                    "Keep your synthetic/household card ID handy when the officer follows up.",
                ],
            },
            "te": {
                "reply": (
                    f"ప్రస్తుతం రేషన్ దుకాణానికి వెళ్లడం మీకు ఇబ్బందిగా ఉందని అర్థమైంది. {hh_note} "
                    "మీ ఫుడ్ సప్లై అధికారి ఇంటి వద్ద సహాయం లేదా నమ్మకమైన కుటుంబ సభ్యుడి/నామినీ ద్వారా సేకరణ ఏర్పాటులో సహాయం చేయగలరు."
                ),
                "steps": [
                    "ఈ సమస్యను సహాయ అభ్యర్థనగా పంపి అధికారికి ప్రయాణ ఇబ్బందిని తెలియజేయండి.",
                    "మీ తరపున నమ్మకమైన కుటుంబ సభ్యుడిని నామినీగా నమోదు చేసుకునే అవకాశాన్ని అడగండి.",
                    "మీ మండలంలో ఇంటి వద్ద లేదా మొబైల్ రేషన్ పంపిణీ సదుపాయం గురించి విచారించండి.",
                    "అధికారి సంప్రదించినప్పుడు మీ కార్డు ఐడిని సిద్ధంగా ఉంచండి.",
                ],
            },
            "hi": {
                "reply": (
                    f"मैं समझ गया कि अभी राशन दुकान तक पहुँचना आपके लिए कठिन है। {hh_note} "
                    "आपके खाद्य आपूर्ति अधिकारी पात्रता के अनुसार घर पर सहायता या अधिकृत परिजन/नॉमिनी के माध्यम से संग्रह में मदद कर सकते हैं।"
                ),
                "steps": [
                    "इसे सहायता अनुरोध के रूप में भेजें ताकि अधिकारी आपकी आवागमन कठिनाई दर्ज करें।",
                    "किसी विश्वसनीय परिवारजन या नॉमिनी को संग्रह के लिए अधिकृत करने के बारे में पूछें।",
                    "अपने क्षेत्र में डोरस्टेप या मोबाइल वितरण सुविधा की जानकारी प्राप्त करें।",
                    "अधिकारी से संपर्क के समय अपनी परिवार/कार्ड आईडी तैयार रखें।",
                ],
            },
        },
        "shop_closed": {
            "en": {
                "reply": (
                    f"I have noted your concern about the ration shop being closed or low on stock. {hh_note} "
                    "You should not lose your monthly access because of a shop or stock issue—an officer can check replenishment and nearby shops."
                ),
                "steps": [
                    f"Submit this request so the Food Supply Officer verifies operating hours and stock register for {shop}.",
                    "Ask if a nearby Fair Price Shop has stock available under portability.",
                    "Note the approximate date and time you visited so the officer can follow up accurately.",
                ],
            },
            "te": {
                "reply": (
                    f"రేషన్ షాప్ మూసి ఉండడం లేదా సరుకుల కొరత సమస్యను నేను నమోదు చేసుకున్నాను. {hh_note} "
                    "షాప్ లేదా స్టాక్ సమస్య వల్ల మీ హక్కు కోల్పోరు—అధికారి నిల్వల రిజిస్టర్ మరియు సమీప షాపులను తనిఖీ చేయగలరు."
                ),
                "steps": [
                    f"{shop} సమయాలు మరియు సరుకుల నిల్వలపై తనిఖీ కోసం సహాయ అభ్యర్థన పంపండి.",
                    "సమీపంలోని వేరే రేషన్ దుకాణంలో పోర్టబిలిటీ ద్వారా సరుకులు అందుబాటులో ఉన్నాయో అడగండి.",
                    "మీరు షాప్‌కు వెళ్లిన తేదీ మరియు సమయాన్ని అధికారికి తెలియజేయండి.",
                ],
            },
            "hi": {
                "reply": (
                    f"मैंने राशन दुकान बंद होने या स्टॉक कम होने की आपकी समस्या दर्ज कर ली है। {hh_note} "
                    "दुकान या स्टॉक की कमी से आपका हक समाप्त नहीं होता—अधिकारी स्टॉक रजिस्टर और पास की दुकान की जांच कर सकते हैं।"
                ),
                "steps": [
                    f"{shop} के खुलने के समय और स्टॉक रजिस्टर की जांच के लिए सहायता अनुरोध भेजें।",
                    "पूछें कि क्या पोर्टेबिलिटी के तहत नजदीकी किसी अन्य राशन दुकान में स्टॉक उपलब्ध है।",
                    "आप किस तारीख और समय पर दुकान गए थे, यह विवरण अधिकारी को बताएं।",
                ],
            },
        },
        "epos_fault": {
            "en": {
                "reply": (
                    f"It sounds like there was an ePoS machine or network issue. {hh_note} "
                    "Missing records caused by machine downtime are not treated as missed collections against your household."
                ),
                "steps": [
                    f"Report the {shop} terminal/connectivity issue via the help request button so technical support is notified.",
                    "Check whether an alternate nearby shop has a working ePoS terminal.",
                    "Your officer will verify the shop downtime log before marking any month as missed.",
                ],
            },
            "te": {
                "reply": (
                    f"ఈ-పాస్ యంత్రం లేదా నెట్‌వర్క్ సమస్య వచ్చినట్లు కనిపిస్తోంది. {hh_note} "
                    "యంత్రం లేదా సిగ్నల్ లోపం వల్ల నమోదు కాని నెలలను మీపై తప్పుగా పరిగణించరు."
                ),
                "steps": [
                    f"{shop} వద్ద టెక్నికల్ సమస్యను అధికారికి తెలియజేయడానికి సహాయ అభ్యర్థన పంపండి.",
                    "సమీపంలోని వేరే రేషన్ షాప్‌లో ఈ-పాస్ యంత్రం పనిచేస్తోందో అడగండి.",
                    "అధికారి షాప్ డౌన్‌టైమ్ లాగ్‌ను తనిఖీ చేసి మీ రికార్డును సరిచేస్తారు.",
                ],
            },
            "hi": {
                "reply": (
                    f"यह ePoS मशीन या नेटवर्क समस्या जैसा लगता है। {hh_note} "
                    "मशीन बंद रहने या सिग्नल न आने के कारण छूटे हुए रिकॉर्ड को आपके खिलाफ नहीं गिना जाता।"
                ),
                "steps": [
                    f"{shop} की मशीन या नेटवर्क दिक्कत की सूचना देने हेतु सहायता अनुरोध भेजें।",
                    "जांचें कि क्या पास की किसी अन्य राशन दुकान पर ePoS मशीन चालू है।",
                    "अधिकारी किसी भी महीने को छूटा मानने से पहले दुकान का डाउनटाइम लॉग सत्यापित करेंगे।",
                ],
            },
        },
        "portability": {
            "en": {
                "reply": (
                    f"I understand you may have moved temporarily or collected rations from another shop. {hh_note} "
                    "Under One Nation One Ration Card portability, collecting at another shop is completely allowed."
                ),
                "steps": [
                    "Let your Food Supply Officer know if you collected from another shop so portability records can be cross-checked.",
                    "Share your temporary location/mandal if you need guidance on the nearest Fair Price Shop.",
                    "Submit this as a Portability help request to keep your household support case accurate.",
                ],
            },
            "te": {
                "reply": (
                    f"మీరు తాత్కాలికంగా వేరే చోటికి వెళ్లి ఉండవచ్చని లేదా వేరే షాపులో రేషన్ తీసుకుని ఉండవచ్చని అర్థమైంది. {hh_note} "
                    "వన్ నేషన్ వన్ రేషన్ కార్డ్ పోర్టబిలిటీ ప్రకారం వేరే షాపులో రేషన్ తీసుకోవడం పూర్తిగా అనుమతించబడింది."
                ),
                "steps": [
                    "మీరు వేరే షాపులో తీసుకున్న వివరాలను అధికారికి తెలియజేయండి, తద్వారా రికార్డు సరిపోలుతుంది.",
                    "సమీప రేషన్ దుకాణం తెలుసుకోవడానికి మీ ప్రస్తుత ప్రాంతాన్ని తెలియజేయండి.",
                    "మీ కేసును అప్‌డేట్ చేయడానికి దీన్ని పోర్టబిలిటీ సహాయ అభ్యర్థనగా పంపండి.",
                ],
            },
            "hi": {
                "reply": (
                    f"मैं समझ गया कि आप अस्थायी रूप से कहीं और चले गए हों या किसी अन्य दुकान से राशन ले रहे हों। {hh_note} "
                    "वन नेशन वन राशन कार्ड पोर्टेबिलिटी के तहत दूसरी दुकान से राशन लेना पूरी तरह अनुमत है।"
                ),
                "steps": [
                    "यदि आपने दूसरी दुकान से राशन लिया है तो अधिकारी को बताएं ताकि पोर्टेबिलिटी रिकॉर्ड मिलान हो सके।",
                    "नजदीकी राशन दुकान जानने के लिए अपना वर्तमान क्षेत्र साझा करें।",
                    "अपना केस अपडेट रखने के लिए इसे पोर्टेबिलिटी सहायता अनुरोध के रूप में भेजें।",
                ],
            },
        },
        "status_check": {
            "en": {
                "reply": (
                    f"Here is your ration status update. {hh_note} "
                    "Remember, missing records are listed as unknown and never count as missed months, and missed collections are never treated as fraud."
                ),
                "steps": [
                    "Check your 6-month collection history table in the portal for exact collected, missed, or unknown months.",
                    "If any month looks wrong, submit a help request so your Food Supply Officer verifies shop records.",
                    "Watch the Support Case Progress section for officer updates and remarks.",
                ],
            },
            "te": {
                "reply": (
                    f"మీ రేషన్ సేకరణ స్థితి వివరాలు ఇవి. {hh_note} "
                    "రికార్డు లేని నెలలు 'తెలియదు'గా మాత్రమే చూపుతాయి, వాటిని మిస్ అయిన నెలలుగా లెక్కించరు."
                ),
                "steps": [
                    "మీ 6 నెలల సేకరణ చరిత్రలో సేకరించిన, మిస్ అయిన, మరియు రికార్డు లేని నెలలను చూడండి.",
                    "ఏదైనా నెల వివరాలు తప్పుగా ఉంటే అధికారి పరిశీలన కోసం సహాయ అభ్యర్థన పంపండి.",
                    "అధికారి అప్‌డేట్ల కోసం సహాయ కేసు పురోగతి విభాగాన్ని గమనించండి.",
                ],
            },
            "hi": {
                "reply": (
                    f"आपकी राशन संग्रह स्थिति का विवरण यह है। {hh_note} "
                    "जिन महीनों का रिकॉर्ड उपलब्ध नहीं है उन्हें 'अज्ञात' माना जाता है, छूटा हुआ नहीं।"
                ),
                "steps": [
                    "पिछले 6 माह के इतिहास में संग्रह हुए, छूटे और अज्ञात महीनों की स्थिति देखें।",
                    "यदि कोई रिकॉर्ड गलत लगे तो सत्यापन हेतु सहायता अनुरोध भेजें।",
                    "अधिकारी के अपडेट के लिए सहायता केस प्रगति अनुभाग देखते रहें।",
                ],
            },
        },
        "other": {
            "en": {
                "reply": (
                    f"Thank you for reaching out to the AEGIS X Voice Helper. {hh_note} "
                    "Could you tell me if the difficulty is about fingerprints, reaching the shop, stock or machine issues, or temporary travel? "
                    "I can classify it and prepare a help request for your Food Supply Officer."
                ),
                "steps": [
                    "Tell me briefly what stopped your ration collection (fingerprint, distance, shop closed, machine fault, or travel).",
                    "Or click 'Submit as Help Request' below so your Food Supply Officer calls you back.",
                    "Your entitlement remains unchanged during review.",
                ],
            },
            "te": {
                "reply": (
                    f"AEGIS X వాయిస్ సహాయకుడిని సంప్రదించినందుకు ధన్యవాదాలు. {hh_note} "
                    "మీ సమస్య వేలిముద్ర, షాప్‌కు వెళ్లడం, స్టాక్ లేదా యంత్ర లోపం, లేదా తాత్కాలిక ప్రయాణం గురించి ఉందో కొంచెం చెప్పగలరా? "
                    "నేను దాన్ని వర్గీకరించి మీ ఫుడ్ సప్లై అధికారికి సహాయ అభ్యర్థనను సిద్ధం చేస్తాను."
                ),
                "steps": [
                    "రేషన్ సేకరణకు అడ్డుపడిన కారణాన్ని చిన్నగా చెప్పండి (వేలిముద్ర, దూరం, షాప్ మూసివేత, యంత్ర లోపం లేదా ప్రయాణం).",
                    "లేదా కింద ఉన్న 'సహాయ అభ్యర్థనగా పంపండి' బటన్‌ను నొక్కండి.",
                    "సమీక్ష సమయంలో మీ రేషన్ అర్హత మారదు.",
                ],
            },
            "hi": {
                "reply": (
                    f"AEGIS X वॉइस सहायक से संपर्क करने के लिए धन्यवाद। {hh_note} "
                    "क्या आप बता सकते हैं कि समस्या फिंगरप्रिंट, दुकान पहुँचने, स्टॉक या मशीन दिक्कत, या अस्थायी प्रवास से जुड़ी है? "
                    "मैं इसे सही श्रेणी में रखकर खाद्य आपूर्ति अधिकारी के लिए सहायता अनुरोध तैयार कर दूँगा।"
                ),
                "steps": [
                    "संक्षेप में बताएं कि राशन लेने में क्या दिक्कत आई (फिंगरप्रिंट, दूरी, दुकान बंद, मशीन समस्या या प्रवास)।",
                    "या नीचे 'सहायता अनुरोध के रूप में भेजें' दबाएं ताकि अधिकारी आपसे संपर्क करें।",
                    "समीक्षा के दौरान आपकी पात्रता में कोई बदलाव नहीं होगा।",
                ],
            },
        },
    }

    chosen = packs.get(category, packs["other"]).get(lang, packs[category]["en"])
    return {
        "spoken_reply": chosen["reply"],
        "solution_steps": chosen["steps"],
        "disclaimer": DISCLAIMERS.get(lang, DISCLAIMERS["en"]),
    }


async def polish_reply_with_sarvam_llm(
    *,
    user_text: str,
    lang: str,
    category_label: str,
    solution_steps: list[str],
    household_context: dict | None,
    history: list[dict] | None = None,
) -> tuple[str | None, int, str | None]:
    """Optional person-to-person conversational reply via Sarvam V2 chat completions."""
    api_key, _ = _resolve_api_key()
    if not api_key:
        return None, 0, "API key not configured"

    model = os.getenv("SARVAM_LLM_MODEL", DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL
    lang_full = {"te": "Telugu (native Telugu script)", "hi": "Hindi (native Devanagari script)", "en": "simple Indian English"}[lang]

    ctx_summary = "No specific household loaded."
    if household_context:
        ctx_summary = json.dumps(
            {
                "household_id": household_context.get("id"),
                "name": household_context.get("name"),
                "district": household_context.get("district"),
                "shop_code": household_context.get("shop_code"),
                "missed_months": household_context.get("missed_months"),
                "unknown_months": household_context.get("unknown_months", []),
                "possible_reason": household_context.get("possible_reason"),
                "case_stage": household_context.get("case_stage"),
                "assigned_officer": household_context.get("assigned_officer"),
            },
            ensure_ascii=False,
        )

    system_prompt = (
        f"You are the friendly, empathetic voice helpline assistant for 'Missed Ration AEGIS X' "
        f"(Andhra Pradesh Food & Civil Supplies synthetic hackathon demo). "
        f"Respond naturally like a helpful person speaking on a live phone call, in {lang_full}. "
        f"Keep your reply concise (2 to 4 short sentences, max 420 characters, no markdown symbols, no bullet symbols) "
        f"so it sounds great when spoken aloud via TTS. "
        f"Detected problem category: {category_label}. "
        f"Grounded household context (synthetic): {ctx_summary}. "
        f"Relevant solution points to weave in naturally: {' | '.join(solution_steps[:3])}. "
        f"Strict safety rules: Never accuse anyone of fraud, never say benefits are cancelled or suspended, "
        f"never invent Aadhaar/phone numbers, never make final eligibility or case decisions — always note that a Food Supply Officer handles final review."
    )

    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    for turn in (history or [])[-6:]:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:500]})
    messages.append({"role": "user", "content": user_text[:600]})

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                SARVAM_CHAT_URL,
                headers={
                    "api-subscription-key": api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": 0.35,
                    "max_tokens": 220,
                },
            )
    except Exception as exc:
        return None, max(0, int((time.perf_counter() - t0) * 1000)), str(exc)

    ms = max(0, int((time.perf_counter() - t0) * 1000))
    if resp.status_code != 200:
        return None, ms, f"LLM HTTP {resp.status_code}"

    try:
        data = resp.json()
        text = data["choices"][0]["message"]["content"].strip()
        # Clean stray markdown/asterisks so TTS speaks naturally
        text = re.sub(r"[*_`#]+", "", text).strip()
        return (text or None), ms, None
    except Exception as exc:
        return None, ms, str(exc)


async def synthesize_speech_sarvam(text: str, language: str = "en") -> dict:
    """Convert reply text into natural base64 WAV audio via Sarvam AI Bulbul TTS."""
    api_key, _ = _resolve_api_key()
    if not api_key:
        return {"audio_base64": None, "audio_mime": None, "tts_error": "Sarvam API key not configured", "tts_ms": 0}

    lang_code = APP_TO_BCP47.get(language, "en-IN")
    model = os.getenv("SARVAM_TTS_MODEL", DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL
    speaker = os.getenv("SARVAM_TTS_SPEAKER", DEFAULT_TTS_SPEAKER).strip() or DEFAULT_TTS_SPEAKER
    clean_text = (text or "").strip()[:2000]
    if not clean_text:
        return {"audio_base64": None, "audio_mime": None, "tts_error": "Empty text for TTS", "tts_ms": 0}

    payload = {
        "text": clean_text,
        "target_language_code": lang_code,
        "model": model,
        "speaker": speaker,
    }

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                SARVAM_TTS_URL,
                headers={
                    "api-subscription-key": api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            # Some older/newer models differ on speaker compatibility — retry once without speaker if 400
            if resp.status_code == 400 and "speaker" in resp.text.lower():
                payload_no_speaker = {k: v for k, v in payload.items() if k != "speaker"}
                resp = await client.post(
                    SARVAM_TTS_URL,
                    headers={
                        "api-subscription-key": api_key,
                        "Content-Type": "application/json",
                    },
                    json=payload_no_speaker,
                )
    except Exception as exc:
        return {
            "audio_base64": None,
            "audio_mime": None,
            "tts_error": f"Sarvam TTS unreachable: {exc}",
            "tts_ms": max(0, int((time.perf_counter() - t0) * 1000)),
        }

    ms = max(0, int((time.perf_counter() - t0) * 1000))
    if resp.status_code != 200:
        return {
            "audio_base64": None,
            "audio_mime": None,
            "tts_error": f"Sarvam TTS HTTP {resp.status_code}: {resp.text[:160]}",
            "tts_ms": ms,
        }

    try:
        body = resp.json()
        audios = body.get("audios") or []
        audio_b64 = audios[0] if audios else None
        return {
            "audio_base64": audio_b64,
            "audio_mime": "audio/wav" if audio_b64 else None,
            "tts_model": model,
            "tts_speaker": speaker,
            "tts_language_code": lang_code,
            "tts_ms": ms,
            "tts_error": None if audio_b64 else "No audio returned by Sarvam TTS",
        }
    except Exception as exc:
        return {"audio_base64": None, "audio_mime": None, "tts_error": str(exc), "tts_ms": ms}


async def process_voice_turn(
    *,
    audio_bytes: bytes | None = None,
    filename: str = "voice.webm",
    content_type: str | None = "audio/webm",
    typed_text: str | None = None,
    language: str = "auto",
    household_context: dict | None = None,
    history: list[dict] | None = None,
    auto_speak: bool = True,
    use_llm: bool = True,
) -> dict:
    """Execute one full speech-to-speech conversational turn."""
    total_start = time.perf_counter()
    stt_ms = 0
    detected_bcp47 = APP_TO_BCP47.get(language, "en-IN") if language in APP_TO_BCP47 else "unknown"

    # 1. Input -> text (via Sarvam STT if audio provided, else typed text)
    if audio_bytes is not None and len(audio_bytes) > 0:
        stt_res = await transcribe_audio(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
            language=language,
            mode="transcribe",
        )
        user_transcript = stt_res["transcript"]
        detected_bcp47 = stt_res["detected_language_code"]
        stt_ms = stt_res["duration_ms"]
    elif typed_text and typed_text.strip():
        user_transcript = typed_text.strip()
        if language in APP_TO_BCP47:
            detected_bcp47 = APP_TO_BCP47[language]
        else:
            guess = detect_script_language(user_transcript) or "en"
            detected_bcp47 = APP_TO_BCP47[guess]
    else:
        raise STTError("Please speak into the microphone or type a message.", status_code=400)

    # Resolve target response language (strictly te / hi / en)
    if language in ("te", "hi", "en"):
        resp_lang = language
    else:
        resp_lang = (
            BCP47_TO_APP.get((detected_bcp47 or "").lower())
            or detect_script_language(user_transcript)
            or (household_context or {}).get("preferred_language")
            or "en"
        )
    if resp_lang not in ("te", "hi", "en"):
        resp_lang = "en"
    resp_bcp47 = APP_TO_BCP47[resp_lang]

    if not user_transcript:
        empty_msg = {
            "te": "క్షమించండి, నాకు స్పష్టంగా వినిపించలేదు. దయచేసి మళ్ళీ చెప్పగలరా?",
            "hi": "माफ कीजिए, मुझे स्पष्ट सुनाई नहीं दिया। कृपया फिर से बोलें।",
            "en": "Sorry, I did not catch that clearly. Could you please say it again?",
        }[resp_lang]
        tts_res = await synthesize_speech_sarvam(empty_msg, resp_lang) if auto_speak else {"audio_base64": None, "audio_mime": None, "tts_ms": 0, "tts_error": None}
        return {
            "user_transcript": "",
            "language": resp_lang,
            "language_code": resp_bcp47,
            "category": "other",
            "help_request_category": "other",
            "category_label": CATEGORY_LABELS["other"][resp_lang],
            "confidence": 0.0,
            "assistant_text": empty_msg,
            "solution_steps": [],
            "reply_source": "rule_based",
            "disclaimer": DISCLAIMERS[resp_lang],
            "audio_base64": tts_res.get("audio_base64"),
            "audio_mime": tts_res.get("audio_mime"),
            "tts_error": tts_res.get("tts_error"),
            "timings_ms": {
                "stt_ms": stt_ms,
                "llm_ms": 0,
                "tts_ms": tts_res.get("tts_ms", 0),
                "total_ms": max(0, int((time.perf_counter() - total_start) * 1000)),
            },
        }

    # 2. Classify problem category
    cls = classify_problem(user_transcript, resp_lang)

    # 3. Build grounded solution pack
    pack = build_solution_pack(cls["category"], resp_lang, household_context)

    # 4. Optional Sarvam LLM conversational polish (falls back cleanly to rule-based)
    assistant_text = pack["spoken_reply"]
    reply_source = "rule_based"
    llm_ms = 0
    llm_error = None
    if use_llm:
        llm_reply, llm_ms, llm_error = await polish_reply_with_sarvam_llm(
            user_text=user_transcript,
            lang=resp_lang,
            category_label=cls["category_label"],
            solution_steps=pack["solution_steps"],
            household_context=household_context,
            history=history,
        )
        if llm_reply:
            assistant_text = llm_reply
            reply_source = "sarvam_llm"

    # 5. Synthesize speech (Sarvam Bulbul TTS)
    if auto_speak:
        tts_res = await synthesize_speech_sarvam(assistant_text, resp_lang)
    else:
        tts_res = {"audio_base64": None, "audio_mime": None, "tts_ms": 0, "tts_error": None}

    return {
        "user_transcript": user_transcript,
        "language": resp_lang,
        "language_code": resp_bcp47,
        "category": cls["category"],
        "help_request_category": cls["help_request_category"],
        "category_label": cls["category_label"],
        "category_labels": cls["category_labels"],
        "confidence": cls["confidence"],
        "matched_keywords": cls["matched_keywords"],
        "assistant_text": assistant_text,
        "solution_steps": pack["solution_steps"],
        "reply_source": reply_source,
        "llm_error": llm_error,
        "disclaimer": pack["disclaimer"],
        "audio_base64": tts_res.get("audio_base64"),
        "audio_mime": tts_res.get("audio_mime"),
        "tts_model": tts_res.get("tts_model"),
        "tts_error": tts_res.get("tts_error"),
        "timings_ms": {
            "stt_ms": stt_ms,
            "llm_ms": llm_ms,
            "tts_ms": tts_res.get("tts_ms", 0),
            "total_ms": max(0, int((time.perf_counter() - total_start) * 1000)),
        },
    }

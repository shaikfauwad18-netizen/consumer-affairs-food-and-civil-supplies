"""Telugu, Hindi, and English translations for Samvad drafts and Beneficiary Portal.

Note: Telugu and Hindi text should be reviewed by native speakers before pilot use.
"""
from __future__ import annotations

REASON_LABELS = {
    "biometric_failure": {
        "en": "Possible biometric authentication failure",
        "te": "బయోమెట్రిక్ ధృవీకరణ సమస్య ఉండవచ్చు (అంచనా)",
        "hi": "संभावित बायोमेट्रिक प्रमाणीकरण समस्या",
    },
    "mobility_access": {
        "en": "Possible shop access or mobility barrier",
        "te": "షాపుకు చేరుకోవడంలో లేదా ప్రయాణంలో ఇబ్బంది ఉండవచ్చు",
        "hi": "दुकान तक पहुँचने या आने-जाने में संभावित बाधा",
    },
    "epos_fault": {
        "en": "Possible ePoS terminal or network fault",
        "te": "ఈ-పాస్ (ePoS) యంత్రం లేదా నెట్‌వర్క్ లోపం ఉండవచ్చు",
        "hi": "संभावित ePoS मशीन या नेटवर्क समस्या",
    },
    "migration_portability": {
        "en": "Possible temporary migration or alternate shop visit",
        "te": "తాత్కాలిక వలస లేదా వేరే షాపు వద్ద సేకరణ అవకాశం",
        "hi": "संभावित अस्थायी प्रवास या अन्य दुकान से संग्रह",
    },
    "stock_gap": {
        "en": "Possible stock availability gap",
        "te": "సరుకుల నిల్వ అందుబాటులో లేకపోవడం ఉండవచ్చు",
        "hi": "संभावित स्टॉक उपलब्धता की कमी",
    },
    "unknown_data": {
        "en": "Unverified — missing transaction records",
        "te": "ధృవీకరించబడలేదు — లావాదేవీ రికార్డులు అందుబాటులో లేవు",
        "hi": "असत्यापित — लेन-देन रिकॉर्ड उपलब्ध नहीं",
    },
    "single_month_gap": {
        "en": "Single month not collected (monitoring only)",
        "te": "ఒక నెల మాత్రమే సేకరణ లేదు (పరిశీలనలో ఉంది)",
        "hi": "केवल एक माह का संग्रह नहीं हुआ (निगरानी में)",
    },
    "irregular_history": {
        "en": "Recent gap after irregular earlier collection",
        "te": "గతంలో క్రమరహిత సేకరణ తర్వాత ఇటీవలి విరామం",
        "hi": "पहले के अनियमित संग्रह के बाद हालिया अंतराल",
    },
    "none": {
        "en": "No interruption detected",
        "te": "ఎలాంటి అంతరాయం గుర్తించబడలేదు",
        "hi": "कोई रुकावट नहीं पाई गई",
    },
}


def generate_samvad_drafts(
    *,
    household_id: str,
    name: str,
    shop_code: str,
    missed_months: int,
    reason_category: str,
) -> dict[str, str]:
    """Generate empathetic, non-accusatory rule-based outreach drafts in te, hi, en."""
    reason_te = REASON_LABELS.get(reason_category, REASON_LABELS["none"])["te"]
    reason_hi = REASON_LABELS.get(reason_category, REASON_LABELS["none"])["hi"]
    reason_en = REASON_LABELS.get(reason_category, REASON_LABELS["none"])["en"]

    if reason_category == "biometric_failure":
        te = (
            f"నమస్కారం {name} గారు (కార్డు ఐడి: {household_id}). గత {missed_months} నెలలుగా "
            f"రేషన్ దుకాణం ({shop_code})లో మీ రేషన్ సేకరణ నమోదు కాలేదు. {reason_te} అని రికార్డులు చూపిస్తున్నాయి. "
            f"దయచేసి సహాయం లేదా ప్రత్యామ్నాయ ధృవీకరణ కోసం మీ ఫుడ్ సప్లై అధికారిని సంప్రదించండి లేదా సహాయ అభ్యర్థన పంపండి. "
            f"(నమూనా సందేశం — పంపబడలేదు)"
        )
        hi = (
            f"नमस्ते {name} जी (परिवार आईडी: {household_id})। पिछले {missed_months} महीनों से "
            f"राशन दुकान ({shop_code}) पर आपका राशन संग्रह दर्ज नहीं हुआ है। रिकॉर्ड के अनुसार {reason_hi} हो सकती है। "
            f"कृपया सहायता या वैकल्पिक सत्यापन के लिए अपने खाद्य आपूर्ति अधिकारी से संपर्क करें या सहायता अनुरोध भेजें। "
            f"(सिम्युलेटेड संदेश — भेजा नहीं गया)"
        )
        en = (
            f"Namaste {name} (Household ID: {household_id}). Our records show no ration collection "
            f"at shop {shop_code} for the past {missed_months} months, with a {reason_en.lower()}. "
            f"No benefits have been changed. Please contact your Food Supply Officer or submit a help request "
            f"for assistance or alternative verification. (Simulated draft — not sent)"
        )
    else:
        te = (
            f"నమస్కారం {name} గారు (కార్డు ఐడి: {household_id}). గత {missed_months} నెలలుగా "
            f"రేషన్ దుకాణం ({shop_code})లో మీ రేషన్ సేకరణ నమోదు కాలేదు ({reason_te}). "
            f"మీకు ఎలాంటి అర్హత మార్పు జరగలేదు. ఏదైనా సహాయం కావాలంటే దయచేసి మీ ఫుడ్ సప్లై అధికారికి తెలియజేయండి. "
            f"(నమూనా సందేశం — పంపబడలేదు)"
        )
        hi = (
            f"नमस्ते {name} जी (परिवार आईडी: {household_id})। पिछले {missed_months} महीनों से "
            f"राशन दुकान ({shop_code}) पर आपका राशन संग्रह दर्ज नहीं हुआ है ({reason_hi})। "
            f"आपकी पात्रता में कोई बदलाव नहीं हुआ है। यदि किसी सहायता की आवश्यकता हो, तो कृपया अपने खाद्य आपूर्ति अधिकारी को सूचित करें। "
            f"(सिम्युलेटेड संदेश — भेजा नहीं गया)"
        )
        en = (
            f"Namaste {name} (Household ID: {household_id}). Our records show no ration collection "
            f"at shop {shop_code} for the past {missed_months} months ({reason_en.lower()}). "
            f"Your entitlement remains unchanged. Please let your Food Supply Officer know if you need support "
            f"or collected from another shop. (Simulated draft — not sent)"
        )

    return {"te": te, "hi": hi, "en": en}


# Complete Beneficiary Portal translations (R9 — full page translated, not just main labels)
BENEFICIARY_UI = {
    "en": {
        "lang_name": "English",
        "portal_title": "My Ration Collection Status",
        "portal_subtitle": "View only your own household records, check status, and ask for help.",
        "synthetic_banner": "Demo mode with synthetic data only. No real Aadhaar, phone, or benefit changes.",
        "native_review_note": "Note: Telugu and Hindi translations require native speaker review before pilot deployment.",
        "household_id": "Household ID",
        "card_type": "Card Type",
        "district": "District",
        "mandal": "Mandal",
        "fps_shop": "Assigned Shop",
        "members": "Members",
        "current_status": "Current Collection Status",
        "status_regular": "Regular collection recorded",
        "status_needs_support": "Missed months detected — officer support available",
        "status_pending_scan": "Status check pending administrator scan",
        "status_unknown": "Some transaction records are missing / unverified",
        "entitlement_assurance": "Your ration entitlement has NOT been suspended or changed. Missed collections are never treated as fraud.",
        "history_title": "6-Month Collection History",
        "col_month": "Month",
        "col_status": "Collection Status",
        "col_auth": "Biometric Issues",
        "col_note": "Note",
        "tx_collected": "Collected",
        "tx_missed": "Not Collected",
        "tx_unknown": "Record Missing (Unknown)",
        "case_title": "Support Case Progress",
        "no_case": "No support case is currently open for your household.",
        "stage_label": "Current Stage",
        "officer_label": "Assigned Officer",
        "not_assigned_yet": "Not assigned yet",
        "messages_title": "Messages From Supply Office (Simulated)",
        "no_messages": "No officer-approved messages yet.",
        "simulated_tag": "SIMULATED",
        "help_title": "Ask for Help",
        "help_subtitle": "Tell the Food Supply Officer if you faced fingerprint issues, travel difficulty, shop closure, or moved temporarily.",
        "help_category": "What kind of help do you need?",
        "cat_biometric": "Fingerprint / biometric issue",
        "cat_mobility": "Difficulty reaching the shop",
        "cat_shop_closed": "Shop closed or stock unavailable",
        "cat_portability": "Collected at another shop / moved temporarily",
        "cat_other": "Other support request",
        "help_message": "Short message (optional details)",
        "help_placeholder": "Write how our officer can help you...",
        "help_submit": "Submit Help Request",
        "voice_record": "Speak (Voice)",
        "voice_stop": "Stop Recording",
        "voice_upload": "Upload Audio",
        "voice_transcribing": "Transcribing with Sarvam AI...",
        "voice_hint": "Speak in Telugu, Hindi, or English (up to 30 sec). Please review the text before submitting.",
        "help_success": "Your help request has been recorded for your Food Supply Officer (simulated demo).",
        "help_history_title": "Your Submitted Help Requests",
        "no_help_requests": "You have not submitted any help requests yet.",
        "possible_barrier_label": "Possible Barrier Noted",
        "stages": {
            "DETECTED": "Gap Detected",
            "PENDING REVIEW": "Pending Officer Review",
            "ASSIGNED": "Officer Assigned",
            "BENEFICIARY CONTACTED": "Household Contacted",
            "ASSISTANCE INITIATED": "Assistance Started",
            "RESOLUTION VERIFIED": "Access Restored & Verified",
        },
        "months": {
            "2026-07": "Jul 2026",
            "2026-08": "Aug 2026",
            "2026-09": "Sep 2026",
            "2026-10": "Oct 2026",
            "2026-11": "Nov 2026",
            "2026-12": "Dec 2026",
        },
    },
    "te": {
        "lang_name": "తెలుగు",
        "portal_title": "నా రేషన్ సేకరణ స్థితి",
        "portal_subtitle": "మీ కుటుంబ రికార్డును మాత్రమే చూడండి, స్థితిని తెలుసుకోండి మరియు సహాయం అడగండి.",
        "synthetic_banner": "ఇది నమూనా (సింథటిక్) డేటాతో కూడిన డెమో మాత్రమే. నిజమైన ఆధార్, ఫోన్ లేదా అర్హత మార్పులు లేవు.",
        "native_review_note": "గమనిక: పైలట్ అమలుకు ముందు తెలుగు మరియు హిందీ అనువాదాలను స్థానిక భాషా నిపుణులు సమీక్షించాలి.",
        "household_id": "కుటుంబ ఐడి",
        "card_type": "కార్డు రకం",
        "district": "జిల్లా",
        "mandal": "మండలం",
        "fps_shop": "రేషన్ దుకాణం",
        "members": "సభ్యులు",
        "current_status": "ప్రస్తుత సేకరణ స్థితి",
        "status_regular": "క్రమమైన రేషన్ సేకరణ నమోదైంది",
        "status_needs_support": "మిస్ అయిన నెలలు గుర్తించబడ్డాయి — అధికారి సహాయం అందుబాటులో ఉంది",
        "status_pending_scan": "అధికారి స్కాన్ తర్వాత స్థితి కనిపిస్తుంది",
        "status_unknown": "కొన్ని నెలల లావాదేవీ రికార్డులు అందుబాటులో లేవు",
        "entitlement_assurance": "మీ రేషన్ అర్హత రద్దు చేయబడలేదు లేదా మార్చబడలేదు. సేకరణ లేకపోవడం మోసంగా పరిగణించబడదు.",
        "history_title": "గత 6 నెలల సేకరణ వివరాలు",
        "col_month": "నెల",
        "col_status": "సేకరణ స్థితి",
        "col_auth": "బయోమెట్రిక్ లోపాలు",
        "col_note": "గమనిక",
        "tx_collected": "సేకరించబడింది",
        "tx_missed": "సేకరించబడలేదు",
        "tx_unknown": "రికార్డు లేదు (తెలియదు)",
        "case_title": "సహాయ కేసు పురోగతి",
        "no_case": "ప్రస్తుతం మీ కుటుంబానికి ఎలాంటి సహాయ కేసు తెరవబడలేదు.",
        "stage_label": "ప్రస్తుత దశ",
        "officer_label": "నియమించబడిన అధికారి",
        "not_assigned_yet": "ఇంకా నియమించబడలేదు",
        "messages_title": "సరఫరా కార్యాలయ సందేశాలు (నమూనా)",
        "no_messages": "ఇంకా అధికారి ఆమోదించిన సందేశాలు లేవు.",
        "simulated_tag": "నమూనా",
        "help_title": "సహాయం అడగండి",
        "help_subtitle": "వేలిముద్ర సమస్య, దుకాణానికి వెళ్లడంలో ఇబ్బంది, షాప్ మూసివేత లేదా తాత్కాలిక వలస ఉంటే అధికారికి తెలియజేయండి.",
        "help_category": "మీకు ఎలాంటి సహాయం కావాలి?",
        "cat_biometric": "వేలిముద్ర / బయోమెట్రిక్ సమస్య",
        "cat_mobility": "దుకాణానికి చేరుకోవడంలో ఇబ్బంది",
        "cat_shop_closed": "షాప్ మూసివేత లేదా సరుకులు లేకపోవడం",
        "cat_portability": "వేరే షాపులో సేకరణ / తాత్కాలిక వలస",
        "cat_other": "ఇతర సహాయ అభ్యర్థన",
        "help_message": "చిన్న సందేశం (అదనపు వివరాలు)",
        "help_placeholder": "అధికారి మీకు ఎలా సహాయం చేయవచ్చో రాయండి...",
        "help_submit": "సహాయ అభ్యర్థన పంపండి",
        "voice_record": "మాట్లాడండి (వాయిస్)",
        "voice_stop": "రికార్డింగ్ ఆపండి",
        "voice_upload": "ఆడియో అప్‌లోడ్",
        "voice_transcribing": "సర్వం AI ద్వారా టెక్స్ట్‌గా మారుతోంది...",
        "voice_hint": "తెలుగు, హిందీ లేదా ఇంగ్లీష్‌లో మాట్లాడండి (30 సెకన్ల లోపు). పంపే ముందు టెక్స్ట్‌ను చూసుకోండి.",
        "help_success": "మీ సహాయ అభ్యర్థన ఫుడ్ సప్లై అధికారి కోసం నమోదు చేయబడింది (నమూనా డెమో).",
        "help_history_title": "మీరు పంపిన సహాయ అభ్యర్థనలు",
        "no_help_requests": "మీరు ఇంకా ఎలాంటి సహాయ అభ్యర్థనలు పంపలేదు.",
        "possible_barrier_label": "గుర్తించిన సంభావ్య కారణం",
        "stages": {
            "DETECTED": "అంతరం గుర్తించబడింది",
            "PENDING REVIEW": "అధికారి సమీక్షలో ఉంది",
            "ASSIGNED": "అధికారి నియమించబడ్డారు",
            "BENEFICIARY CONTACTED": "కుటుంబాన్ని సంప్రదించారు",
            "ASSISTANCE INITIATED": "సహాయం ప్రారంభమైంది",
            "RESOLUTION VERIFIED": "సమస్య పరిష్కారమైంది",
        },
        "months": {
            "2026-07": "జూలై 2026",
            "2026-08": "ఆగస్టు 2026",
            "2026-09": "సెప్టెంబర్ 2026",
            "2026-10": "అక్టోబర్ 2026",
            "2026-11": "నవంబర్ 2026",
            "2026-12": "డిసెంబర్ 2026",
        },
    },
    "hi": {
        "lang_name": "हिन्दी",
        "portal_title": "मेरे राशन संग्रह की स्थिति",
        "portal_subtitle": "केवल अपने परिवार का रिकॉर्ड देखें, स्थिति जाँचें और सहायता मांगें।",
        "synthetic_banner": "यह केवल सिंथेटिक (नकली) डेटा के साथ डेमो है। कोई वास्तविक आधार, फ़ोन या पात्रता बदलाव नहीं।",
        "native_review_note": "नोट: पायलट से पहले तेलुगु और हिंदी अनुवाद की स्थानीय भाषी विशेषज्ञों द्वारा समीक्षा आवश्यक है।",
        "household_id": "परिवार आईडी",
        "card_type": "कार्ड प्रकार",
        "district": "जिला",
        "mandal": "मंडल",
        "fps_shop": "आवंटित दुकान",
        "members": "सदस्य",
        "current_status": "वर्तमान संग्रह स्थिति",
        "status_regular": "नियमित राशन संग्रह दर्ज है",
        "status_needs_support": "छूटे हुए महीने पाए गए — अधिकारी सहायता उपलब्ध है",
        "status_pending_scan": "अधिकारी स्कैन के बाद स्थिति दिखाई देगी",
        "status_unknown": "कुछ लेन-देन रिकॉर्ड उपलब्ध नहीं / असत्यापित हैं",
        "entitlement_assurance": "आपकी राशन पात्रता निलंबित या बदली नहीं गई है। संग्रह छूटने को कभी धोखाधड़ी नहीं माना जाता।",
        "history_title": "पिछले 6 माह का संग्रह इतिहास",
        "col_month": "माह",
        "col_status": "संग्रह स्थिति",
        "col_auth": "बायोमेट्रिक समस्याएँ",
        "col_note": "टिप्पणी",
        "tx_collected": "संग्रह हुआ",
        "tx_missed": "संग्रह नहीं हुआ",
        "tx_unknown": "रिकॉर्ड अनुपलब्ध (अज्ञात)",
        "case_title": "सहायता केस प्रगति",
        "no_case": "आपके परिवार के लिए अभी कोई सहायता केस खुला नहीं है।",
        "stage_label": "वर्तमान चरण",
        "officer_label": "नियुक्त अधिकारी",
        "not_assigned_yet": "अभी नियुक्त नहीं",
        "messages_title": "आपूर्ति कार्यालय के संदेश (सिम्युलेटेड)",
        "no_messages": "अभी कोई अधिकारी-स्वीकृत संदेश नहीं है।",
        "simulated_tag": "सिम्युलेटेड",
        "help_title": "सहायता मांगें",
        "help_subtitle": "यदि फिंगरप्रिंट समस्या, दुकान पहुँचने में कठिनाई, स्टॉक कमी या अस्थायी प्रवास हुआ है तो अधिकारी को बताएं।",
        "help_category": "आपको किस प्रकार की सहायता चाहिए?",
        "cat_biometric": "फिंगरप्रिंट / बायोमेट्रिक समस्या",
        "cat_mobility": "दुकान तक पहुँचने में कठिनाई",
        "cat_shop_closed": "दुकान बंद या स्टॉक उपलब्ध नहीं",
        "cat_portability": "अन्य दुकान से संग्रह / अस्थायी प्रवास",
        "cat_other": "अन्य सहायता अनुरोध",
        "help_message": "संक्षिप्त संदेश (वैकल्पिक विवरण)",
        "help_placeholder": "लिखें कि हमारे अधिकारी आपकी कैसे मदद कर सकते हैं...",
        "help_submit": "सहायता अनुरोध भेजें",
        "voice_record": "बोलकर लिखें (आवाज़)",
        "voice_stop": "रिकॉर्डिंग रोकें",
        "voice_upload": "ऑडियो अपलोड",
        "voice_transcribing": "सर्वम AI से टेक्स्ट बनाया जा रहा है...",
        "voice_hint": "तेलुगु, हिंदी या अंग्रेजी में बोलें (30 सेकंड तक)। भेजने से पहले टेक्स्ट जांच लें।",
        "help_success": "आपका सहायता अनुरोध खाद्य आपूर्ति अधिकारी के लिए दर्ज हो गया है (सिम्युलेटेड डेमो)।",
        "help_history_title": "आपके भेजे गए सहायता अनुरोध",
        "no_help_requests": "आपने अभी तक कोई सहायता अनुरोध नहीं भेजा है।",
        "possible_barrier_label": "संभावित बाधा",
        "stages": {
            "DETECTED": "अंतराल पहचाना गया",
            "PENDING REVIEW": "अधिकारी समीक्षा लंबित",
            "ASSIGNED": "अधिकारी नियुक्त",
            "BENEFICIARY CONTACTED": "परिवार से संपर्क हुआ",
            "ASSISTANCE INITIATED": "सहायता शुरू हुई",
            "RESOLUTION VERIFIED": "पहुँच बहाल एवं सत्यापित",
        },
        "months": {
            "2026-07": "जुलाई 2026",
            "2026-08": "अगस्त 2026",
            "2026-09": "सितंबर 2026",
            "2026-10": "अक्टूबर 2026",
            "2026-11": "नवंबर 2026",
            "2026-12": "दिसंबर 2026",
        },
    },
}

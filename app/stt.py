"""Sarvam AI Speech-to-Text integration for Missed Ration AEGIS X.

Reads SERVAM_API_KEY (matching .env.example) with fallback to SARVAM_API_KEY.
Safety boundary: STT only transcribes spoken audio into editable text fields.
It never decides flags, priority, eligibility, or fraud, and never auto-sends
messages or advances cases without human review.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from app.config import BASE_DIR

# Load .env from project root without overriding explicit process env vars
load_dotenv(BASE_DIR / ".env", override=False)

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
DEFAULT_STT_MODEL = "saaras:v4"
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB

LANGUAGE_MAP = {
    "te": "te-IN",
    "hi": "hi-IN",
    "en": "en-IN",
    "te-in": "te-IN",
    "hi-in": "hi-IN",
    "en-in": "en-IN",
    "auto": "unknown",
    "unknown": "unknown",
}

ALLOWED_MODES = ("transcribe", "translate", "verbatim", "translit", "codemix")

ALLOWED_EXTENSIONS = {
    ".wav",
    ".mp3",
    ".webm",
    ".ogg",
    ".oga",
    ".m4a",
    ".mp4",
    ".aac",
    ".flac",
    ".amr",
}

EXT_TO_MIME = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".amr": "audio/amr",
}

PLACEHOLDER_KEYS = {"", "xyz", "your_api_key", "your_sarvam_api_key", "changeme"}


class STTError(Exception):
    """Structured error raised for Speech-to-Text failures."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _resolve_api_key() -> tuple[str | None, str | None]:
    """Return (api_key, env_var_name) without ever logging the key value."""
    for env_name in ("SERVAM_API_KEY", "SARVAM_API_KEY"):
        raw = os.getenv(env_name, "").strip().strip('"').strip("'")
        if raw and raw.lower() not in PLACEHOLDER_KEYS:
            return raw, env_name
    return None, None


def get_stt_status() -> dict:
    """Return non-sensitive Sarvam STT configuration metadata."""
    key, env_name = _resolve_api_key()
    model = os.getenv("SARVAM_STT_MODEL", DEFAULT_STT_MODEL).strip() or DEFAULT_STT_MODEL
    return {
        "provider": "Sarvam AI",
        "model": model,
        "configured": bool(key),
        "env_var_detected": env_name,
        "supported_languages": ["te-IN", "hi-IN", "en-IN", "unknown"],
        "supported_modes": list(ALLOWED_MODES),
        "max_file_mb": MAX_AUDIO_BYTES // (1024 * 1024),
        "sync_max_seconds_note": "Sarvam synchronous REST STT supports clips up to 30 seconds.",
    }


def normalize_language_code(language: str | None) -> str:
    if not language:
        return "unknown"
    key = language.strip().lower()
    if key in LANGUAGE_MAP:
        return LANGUAGE_MAP[key]
    raise STTError(
        f"Unsupported language '{language}'. Use te, hi, en, or auto.",
        status_code=400,
    )


def normalize_content_type(content_type: str | None, filename: str) -> str:
    """Strip codec parameters (e.g. 'audio/webm;codecs=opus' -> 'audio/webm')."""
    ext = Path(filename or "audio.webm").suffix.lower()
    if content_type:
        base = content_type.split(";", 1)[0].strip().lower()
        if base.startswith("audio/") or base == "video/webm":
            return "audio/webm" if base == "video/webm" else base
    return EXT_TO_MIME.get(ext, "audio/wav")


def validate_audio_upload(filename: str, content_type: str | None, audio_bytes: bytes) -> tuple[str, str]:
    if not audio_bytes:
        raise STTError("Uploaded audio file is empty.", status_code=400)
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise STTError(
            f"Audio file exceeds the {MAX_AUDIO_BYTES // (1024 * 1024)} MB limit.",
            status_code=400,
        )
    safe_name = Path(filename or "recording.webm").name or "recording.webm"
    ext = Path(safe_name).suffix.lower()
    clean_mime = normalize_content_type(content_type, safe_name)
    if ext and ext not in ALLOWED_EXTENSIONS and not clean_mime.startswith("audio/"):
        raise STTError(
            f"Unsupported audio format '{ext}'. Upload wav, mp3, webm, ogg, m4a, or flac.",
            status_code=400,
        )
    if not ext:
        safe_name = f"{safe_name}.webm"
    return safe_name, clean_mime


async def transcribe_audio(
    *,
    audio_bytes: bytes,
    filename: str = "recording.webm",
    content_type: str | None = "audio/webm",
    language: str | None = "te",
    mode: str = "transcribe",
) -> dict:
    """Send an audio clip to Sarvam AI REST STT and return the transcript."""
    api_key, _env_name = _resolve_api_key()
    if not api_key:
        raise STTError(
            "Sarvam AI API key is not configured. Set SERVAM_API_KEY in .env and restart the server.",
            status_code=503,
        )

    lang_code = normalize_language_code(language)
    clean_mode = (mode or "transcribe").strip().lower()
    if clean_mode not in ALLOWED_MODES:
        raise STTError(
            f"Unsupported mode '{mode}'. Allowed: {', '.join(ALLOWED_MODES)}.",
            status_code=400,
        )

    safe_name, clean_mime = validate_audio_upload(filename, content_type, audio_bytes)
    model = os.getenv("SARVAM_STT_MODEL", DEFAULT_STT_MODEL).strip() or DEFAULT_STT_MODEL

    form_data = {
        "model": model,
        "language_code": lang_code,
        "mode": clean_mode,
    }
    headers = {
        "api-subscription-key": api_key,
    }
    files = {
        "file": (safe_name, audio_bytes, clean_mime),
    }

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                SARVAM_STT_URL,
                headers=headers,
                data=form_data,
                files=files,
            )
    except httpx.TimeoutException as exc:
        raise STTError(
            "Sarvam AI speech-to-text request timed out. Please try a shorter clip (under 30 seconds).",
            status_code=504,
        ) from exc
    except httpx.HTTPError as exc:
        raise STTError(
            f"Could not reach Sarvam AI speech-to-text service: {exc}",
            status_code=502,
        ) from exc

    duration_ms = max(0, int((time.perf_counter() - t0) * 1000))

    if resp.status_code != 200:
        detail = ""
        try:
            err_json = resp.json()
            if isinstance(err_json, dict):
                err_obj = err_json.get("error")
                if isinstance(err_obj, dict):
                    detail = err_obj.get("message", "")
                elif isinstance(err_obj, str):
                    detail = err_obj
                else:
                    detail = err_json.get("message") or err_json.get("detail") or ""
        except Exception:
            detail = resp.text[:240]
        if resp.status_code in (401, 403):
            raise STTError(
                "Sarvam AI rejected the API key. Check SERVAM_API_KEY in .env.",
                status_code=401,
            )
        raise STTError(
            f"Sarvam AI STT error ({resp.status_code}): {detail or 'Transcription failed.'}",
            status_code=502 if resp.status_code >= 500 else resp.status_code,
        )

    payload = resp.json()
    transcript = (payload.get("transcript") or "").strip()
    detected_lang = payload.get("language_code") or lang_code
    return {
        "provider": "Sarvam AI",
        "model": model,
        "mode": clean_mode,
        "requested_language_code": lang_code,
        "detected_language_code": detected_lang,
        "transcript": transcript,
        "request_id": payload.get("request_id"),
        "duration_ms": duration_ms,
        "human_review_required": True,
    }

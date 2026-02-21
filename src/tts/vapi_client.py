"""Vapi-backed TTS helper using Vapi's OpenAI-compatible chat endpoints."""

import base64
import json
import pathlib
import uuid
from typing import Any, Optional

import requests

from src.config import settings


def _decode_base64_audio(value: Any) -> Optional[bytes]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return base64.b64decode(value)
    except Exception:
        return None


def _extract_audio_bytes(payload: Any) -> Optional[bytes]:
    """
    Extract base64 audio bytes from known OpenAI-compatible response shapes.
    Supports both chat/completions and responses-style payloads.
    """
    if not isinstance(payload, dict):
        return None

    # chat.completions style: choices[0].message.audio.data
    try:
        choices = payload.get("choices", [])
        if choices:
            message = (choices[0] or {}).get("message", {})
            audio = message.get("audio", {})
            audio_data = audio.get("data")
            decoded = _decode_base64_audio(audio_data)
            if decoded:
                return decoded
    except Exception:
        pass

    # responses style: output[*].content[*].audio.data
    try:
        for item in payload.get("output", []):
            for content in item.get("content", []):
                audio = content.get("audio") if isinstance(content, dict) else None
                if isinstance(audio, dict):
                    decoded = _decode_base64_audio(audio.get("data"))
                    if decoded:
                        return decoded
                decoded = _decode_base64_audio(content.get("data") if isinstance(content, dict) else None)
                if decoded:
                    return decoded
    except Exception:
        pass

    # Generic fallback shapes
    for key_path in (
        ("audio", "data"),
        ("output_audio",),
        ("data",),
    ):
        try:
            value: Any = payload
            for key in key_path:
                value = value.get(key) if isinstance(value, dict) else None
            decoded = _decode_base64_audio(value)
            if decoded:
                return decoded
        except Exception:
            continue

    return None


def synthesize_speech_wav(text: str, output_path: Optional[str] = None, voice_id: Optional[str] = None) -> str:
    """Synthesize text to WAV audio via Vapi."""
    if not settings.vapi_private_key:
        raise RuntimeError("Vapi private key is not configured (set VAPI_PRIVATE_KEY in .env).")

    if not text or not text.strip():
        raise RuntimeError("Cannot synthesize empty text.")

    out_path = pathlib.Path(output_path) if output_path else pathlib.Path("src/outputs/audio") / f"vapi_{uuid.uuid4().hex[:8]}.wav"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    voice = (
        voice_id
        or settings.vapi_voice_id_default
        or settings.vapi_voice_id
        or "alloy"
    )
    model = settings.vapi_model or "gpt-4o-mini"
    base_url = (settings.vapi_base_url or "https://api.vapi.ai").rstrip("/")

    headers = {
        "Authorization": f"Bearer {settings.vapi_private_key}",
        "Content-Type": "application/json",
    }

    # Vapi OpenAI-compat commonly uses /chat as base URL.
    # Try OpenAI TTS endpoint forms first (binary WAV response).
    speech_payload = {
        "model": model,
        "voice": voice,
        "input": text,
        "format": "wav",
    }
    # Keep compatibility with APIs that expect response_format.
    speech_payload_alt = {
        "model": model,
        "voice": voice,
        "input": text,
        "response_format": "wav",
    }
    # Fallback: chat/completions-style audio output in JSON/base64.
    completions_payload = {
        "model": model,
        "messages": [{"role": "user", "content": text}],
        "modalities": ["text", "audio"],
        "audio": {"voice": voice, "format": "wav"},
        "temperature": 0,
    }

    attempts = [
        (f"{base_url}/chat/audio/speech", speech_payload, "binary"),
        (f"{base_url}/chat/audio/speech", speech_payload_alt, "binary"),
        (f"{base_url}/audio/speech", speech_payload, "binary"),
        (f"{base_url}/audio/speech", speech_payload_alt, "binary"),
        (f"{base_url}/chat/completions", completions_payload, "json_audio"),
    ]

    errors = []
    for url, payload, mode in attempts:
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=60)
            if response.status_code >= 400:
                body = response.text[:400]
                errors.append(f"{url} -> {response.status_code}: {body}")
                continue

            if mode == "binary":
                ctype = (response.headers.get("Content-Type") or "").lower()
                # Some servers return octet-stream for wav, so accept either.
                if "audio" in ctype or "octet-stream" in ctype or response.content:
                    out_path.write_bytes(response.content)
                    return str(out_path)
                errors.append(f"{url} returned non-audio content-type: {ctype}")
                continue

            body = response.json()
            audio_bytes = _extract_audio_bytes(body)
            if audio_bytes:
                out_path.write_bytes(audio_bytes)
                return str(out_path)
            errors.append(f"{url} returned JSON without recognized audio payload: {json.dumps(body)[:400]}")
        except Exception as e:
            errors.append(f"{url} request failed: {e}")

    last_error = errors[-1] if errors else "Unknown Vapi error."
    raise RuntimeError(
        "Vapi TTS request failed. Confirm your Vapi API key/voice settings and endpoint compatibility. "
        f"Last error: {last_error}"
    )


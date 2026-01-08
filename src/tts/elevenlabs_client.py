"""ElevenLabs TTS client for generating speech audio."""

import requests
import os
import pathlib
from typing import Optional
from src.config import settings


def generate_speech(text: str, voice_id: str, output_path: Optional[str] = None) -> str:
    """
    Generate speech audio using ElevenLabs TTS.
    
    Args:
        text: Text to convert to speech
        voice_id: ElevenLabs voice ID
        output_path: Optional path to save audio file (default: saves to outputs/)
        
    Returns:
        Path to generated audio file
        
    Raises:
        RuntimeError: If API call fails
    """
    if not settings.elevenlabs_api_key:
        raise RuntimeError("ElevenLabs API key not configured. Get free API key at https://elevenlabs.io")
    
    url = f"{settings.elevenlabs_base_url}/text-to-speech/{voice_id}"
    headers = {
        "Accept": "audio/mpeg",
        "Content-Type": "application/json",
        "xi-api-key": settings.elevenlabs_api_key
    }
    
    payload = {
        "text": text,
        "model_id": "eleven_turbo_v2_5",  # Free tier model (updated)
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.5
        }
    }
    
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        
        # Save audio file
        if output_path is None:
            output_dir = pathlib.Path("src/outputs/audio")
            output_dir.mkdir(parents=True, exist_ok=True)
            import uuid
            output_path = output_dir / f"speech_{uuid.uuid4().hex[:8]}.mp3"
        else:
            output_path = pathlib.Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
        
        output_path.write_bytes(response.content)
        
        return str(output_path)
    except Exception as e:
        raise RuntimeError(f"ElevenLabs TTS error: {str(e)}")


def get_available_voices() -> list:
    """
    Get list of available ElevenLabs voices.
    
    Returns:
        List of voice dictionaries
    """
    if not settings.elevenlabs_api_key:
        return []
    
    url = f"{settings.elevenlabs_base_url}/voices"
    headers = {"xi-api-key": settings.elevenlabs_api_key}
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data.get("voices", [])
    except Exception as e:
        raise RuntimeError(f"Error fetching voices: {str(e)}")


from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import pathlib
from src.rag.answerer import synthesize_answer
from src.rag.prompts import PERSONAS
from src.server.deps import did_create_talk, did_wait_result
from src.config import settings
import re


app = FastAPI()


class AskPayload(BaseModel):
    query: str
    mode: str = "avatar"
    persona: Optional[dict] = None


class VideoPayload(BaseModel):
    query: str
    persona_key: str = "tocqueville"  # "tocqueville" or "weber"
    mode: str = "avatar"


@app.get("/")
def root():
    return {
        "message": "Philosophy Education Avatar API",
        "endpoints": {
            "/ask": "Get text answer",
            "/ask/speak": "Get answer and speak it directly (live interaction)",
            "/ask/video": "Get video answer (D-ID) - requires setup",
            "/personas": "List available personas",
            "/audio/{filename}": "Download audio file"
        }
    }


@app.get("/personas")
def list_personas():
    """List available personas."""
    return {
        "personas": {
            key: {
                "name": info["name"],
                "core": info["core"],
                "era": info["era"],
                "style": info["style"]
            }
            for key, info in PERSONAS.items()
        }
    }


@app.post("/ask")
def ask(p: AskPayload):
    """Get text answer from avatar."""
    # Default to Tocqueville if no persona specified
    if p.persona is None:
        p.persona = {"key": "tocqueville", "name": PERSONAS["tocqueville"]["name"]}
    
    res = synthesize_answer(p.query, p.persona, p.mode)
    return res


@app.post("/ask/video")
def ask_video(p: VideoPayload):
    """
    Get video answer from avatar using D-ID.
    Returns video URL after generation.
    """
    if not settings.did_api_key:
        raise HTTPException(status_code=500, detail="D-ID API key not configured")
    
    # Get persona
    if p.persona_key.lower() not in PERSONAS:
        raise HTTPException(status_code=400, detail=f"Unknown persona: {p.persona_key}")
    
    persona_info = PERSONAS[p.persona_key.lower()]
    persona = {"key": p.persona_key.lower(), "name": persona_info["name"]}
    
    # Get text answer
    try:
        answer_data = synthesize_answer(p.query, persona, p.mode)
        answer_text = answer_data.get("answer", answer_data.get("final", ""))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating answer: {str(e)}")
    
    # Extract just the answer text (remove citations for D-ID)
    # Remove "Final Answer:" header and citations section
    answer_text = re.sub(r'Final Answer:\s*', '', answer_text, flags=re.IGNORECASE)
    answer_text = re.sub(r'\n\nCitations:.*', '', answer_text, flags=re.DOTALL)
    answer_text = answer_text.strip()
    
    # Limit length for D-ID (they have limits)
    if len(answer_text) > 1000:
        answer_text = answer_text[:1000] + "..."
    
    # Get D-ID configuration for persona
    if p.persona_key.lower() == "tocqueville":
        source_url = settings.tocqueville_source_url
        voice_preset = settings.tocqueville_voice_preset
    else:  # weber
        source_url = settings.weber_source_url
        voice_preset = settings.weber_voice_preset
    
    if not source_url:
        raise HTTPException(
            status_code=500, 
            detail=f"D-ID source URL not configured for {p.persona_key}"
        )
    
    # Create D-ID talk
    try:
        job_id = did_create_talk(answer_text, source_url, voice_preset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"D-ID error: {str(e)}")
    
    # Wait for result
    try:
        video_url = did_wait_result(job_id, poll=2, timeout_sec=120)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"D-ID generation timeout/error: {str(e)}")
    
    return {
        "job_id": job_id,
        "video_url": video_url,
        "answer_text": answer_text,
        "persona": persona_info["name"]
    }


class AudioPayload(BaseModel):
    query: str
    persona_key: str = "tocqueville"
    mode: str = "avatar"


@app.post("/ask/speak")
def ask_speak(p: AudioPayload):
    """
    Get answer text (client will speak it locally).
    Returns text for client-side TTS.
    """
    # Get persona
    if p.persona_key.lower() not in PERSONAS:
        raise HTTPException(status_code=400, detail=f"Unknown persona: {p.persona_key}")
    
    persona_info = PERSONAS[p.persona_key.lower()]
    persona = {"key": p.persona_key.lower(), "name": persona_info["name"]}
    
    # Get text answer
    try:
        answer_data = synthesize_answer(p.query, persona, p.mode)
        answer_text = answer_data.get("answer", answer_data.get("final", ""))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating answer: {str(e)}")
    
    # Clean answer text (remove citations for TTS)
    answer_text = re.sub(r'Final Answer:\s*', '', answer_text, flags=re.IGNORECASE)
    answer_text = re.sub(r'\n\nCitations:.*', '', answer_text, flags=re.DOTALL)
    answer_text = re.sub(r'\(source:.*?\)', '', answer_text)  # Remove inline citations
    answer_text = answer_text.strip()
    
    return {
        "answer_text": answer_text,
        "persona": persona_info["name"]
    }


@app.get("/audio/{filename}")
def get_audio(filename: str):
    """Serve audio files."""
    import os
    audio_path = pathlib.Path("src/outputs/audio") / filename
    # Resolve to absolute path
    audio_path = audio_path.resolve()
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail=f"Audio file not found: {filename}")
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail=f"Not a file: {filename}")
    return FileResponse(str(audio_path), media_type="audio/mpeg", filename=filename)


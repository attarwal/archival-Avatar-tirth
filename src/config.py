from typing import Optional
try:
    from pydantic_settings import BaseSettings
except ImportError:
    from pydantic import BaseSettings  # Fallback for pydantic v1


class Settings(BaseSettings):
    # Embeddings Configuration
    embeddings_provider: str = "local"  # Options: "local" or "openai"
    openai_api_key: Optional[str] = None
    sentence_transformer: str = "all-MiniLM-L6-v2"
    
    # Vector Database
    vector_db_path: str = "./vectordb"
    coll_avatars: str = "avatars"  # Legacy: kept for backward compatibility
    coll_instructor: str = "instructor"
    # Per-author collections
    coll_tocqueville: str = "tocqueville"
    coll_weber: str = "weber"
    coll_kant: str = "kant"
    
    # LLM Configuration
    llm_provider: str = "ollama"  # Options: "ollama", "openai", "anthropic", "local"
    ollama_base_url: str = "http://localhost:11434"  # Ollama API URL
    ollama_model: str = "mistral"  # Default Ollama model (mistral, llama2, llama3, etc.)
    openai_model: str = "gpt-4"  # OpenAI model if using OpenAI
    anthropic_api_key: Optional[str] = None
    anthropic_model: str = "claude-3-opus-20240229"
    
    # D-ID Configuration (optional - can use ElevenLabs instead)
    did_api_key: Optional[str] = None
    did_base_url: str = "https://api.d-id.com"
    
    # TTS Configuration (using Piper - local, high-quality neural TTS)
    tts_provider: str = "piper"  # Options: "piper" (local neural TTS), "vapi" (cloud), "pyttsx3" (fallback)
    piper_voice: str = "en_US-lessac-medium"  # Piper voice model
    piper_voice_tocqueville: Optional[str] = None
    piper_voice_kant: Optional[str] = None
    piper_voice_weber: Optional[str] = None
    piper_voice_default: Optional[str] = None
    tts_voice_rate: int = 150  # Words per minute (for pyttsx3 fallback)
    tts_voice_volume: float = 0.9  # 0.0 to 1.0
    vapi_base_url: str = "https://api.vapi.ai"
    vapi_private_key: Optional[str] = None
    vapi_public_key: Optional[str] = None
    vapi_voice_id: Optional[str] = None  # Optional OpenAI-style audio voice (alloy, nova, etc.)
    vapi_voice_id_tocqueville: Optional[str] = None
    vapi_voice_id_kant: Optional[str] = None
    vapi_voice_id_weber: Optional[str] = None
    vapi_voice_id_default: Optional[str] = None
    vapi_model: str = "gpt-4o-mini"
    
    # Lip Sync Configuration
    rhubarb_path: Optional[str] = None  # Path to Rhubarb Lip Sync binary (auto-detect if None)
    enable_lip_sync: bool = True  # Enable Rhubarb lip sync for 2D mouth animation
    
    # Persona D-ID Configuration (optional)
    tocqueville_voice_preset: str = "en-US-Adam"
    tocqueville_source_url: Optional[str] = None
    weber_voice_preset: str = "en-US-Adam"
    weber_source_url: Optional[str] = None
    
    # ASR Configuration (using faster-whisper)
    asr_provider: str = "faster-whisper"  # Options: "faster-whisper", "whisper" (legacy)
    whisper_model: str = "base"  # Options: tiny, base, small, medium, large-v2, large-v3
    use_vad: bool = True  # Use Silero VAD for voice activity detection
    vad_threshold: float = 0.5  # VAD threshold (0.0 to 1.0)
    # Interrupt sensitivity: 0.0 = very sensitive (easy to trigger), 1.0 = very strict (fewer false positives)
    interrupt_sensitivity: float = 0.1  # Lower = easier to interrupt avatar by speaking
    interrupt_debug: bool = False  # Log when interrupt listener starts/triggers (for troubleshooting)
    
    # Zoom SDK Configuration (optional - for meeting integration)
    zoom_account_id: Optional[str] = None
    zoom_client_id: Optional[str] = None
    zoom_client_secret: Optional[str] = None
    
    # Application Settings
    debug: bool = False
    audio_debug: bool = False
    log_level: str = "INFO"

    # Avatar Animation Interpolation (offline-generated frames)
    use_interpolated_frames: bool = True
    interpolated_fps: int = 20

    class Config:
        env_file = ".env"
        extra = "ignore"  # Ignore extra fields in .env (like old elevenlabs_api_key)


settings = Settings()


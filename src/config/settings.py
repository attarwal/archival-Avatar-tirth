"""
Configuration management for the Avatar Teaching Agent system.
"""

from pydantic import BaseSettings, Field
from typing import Optional
import os

class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # API Keys
    openai_api_key: str = Field(..., env="OPENAI_API_KEY")
    elevenlabs_api_key: Optional[str] = Field(None, env="ELEVENLABS_API_KEY")
    zoom_sdk_key: Optional[str] = Field(None, env="ZOOM_SDK_KEY")
    zoom_sdk_secret: Optional[str] = Field(None, env="ZOOM_SDK_SECRET")
    
    # Model Configuration
    openai_model: str = Field("gpt-4", env="OPENAI_MODEL")
    whisper_model: str = Field("whisper-1", env="WHISPER_MODEL")
    
    # Database Configuration
    database_url: str = Field("sqlite:///./avatar_system.db", env="DATABASE_URL")
    redis_url: str = Field("redis://localhost:6379", env="REDIS_URL")
    chroma_persist_directory: str = Field("./data/chroma_db", env="CHROMA_PERSIST_DIRECTORY")
    
    # Model Cache Directories
    model_cache_dir: str = Field("./models", env="MODEL_CACHE_DIR")
    voice_model_dir: str = Field("./models/voice", env="VOICE_MODEL_DIR")
    avatar_model_dir: str = Field("./models/avatar", env="AVATAR_MODEL_DIR")
    
    # Audio/Video Settings
    audio_sample_rate: int = Field(16000, env="AUDIO_SAMPLE_RATE")
    video_fps: int = Field(30, env="VIDEO_FPS")
    video_width: int = Field(512, env="VIDEO_WIDTH")
    video_height: int = Field(512, env="VIDEO_HEIGHT")
    
    # Performance Settings
    max_concurrent_requests: int = Field(5, env="MAX_CONCURRENT_REQUESTS")
    gpu_memory_fraction: float = Field(0.8, env="GPU_MEMORY_FRACTION")
    enable_tensorrt: bool = Field(True, env="ENABLE_TENSORRT")
    
    # Security & Ethics
    enable_watermarking: bool = Field(True, env="ENABLE_WATERMARKING")
    consent_required: bool = Field(True, env="CONSENT_REQUIRED")
    data_retention_days: int = Field(30, env="DATA_RETENTION_DAYS")
    
    # Logging
    log_level: str = Field("INFO", env="LOG_LEVEL")
    log_file: str = Field("./logs/avatar_system.log", env="LOG_FILE")
    
    # Latency Targets (in seconds)
    target_asr_latency: float = Field(0.5, env="TARGET_ASR_LATENCY")
    target_rag_latency: float = Field(0.3, env="TARGET_RAG_LATENCY")
    target_llm_latency: float = Field(1.0, env="TARGET_LLM_LATENCY")
    target_tts_latency: float = Field(0.8, env="TARGET_TTS_LATENCY")
    target_avatar_latency: float = Field(0.4, env="TARGET_AVATAR_LATENCY")
    
    class Config:
        env_file = ".env"
        case_sensitive = False

# Global settings instance
settings = Settings()

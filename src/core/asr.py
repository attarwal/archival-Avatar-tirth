"""
Automatic Speech Recognition (ASR) module using OpenAI Whisper.
Handles real-time audio transcription with low latency.
"""

import asyncio
import io
import tempfile
from typing import Optional
import whisper
import torch
import numpy as np
from loguru import logger

from src.core.config import Settings

class ASRProcessor:
    """Real-time ASR processor using OpenAI Whisper."""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        
    async def initialize(self):
        """Initialize the Whisper model."""
        logger.info(f"Loading Whisper model: {self.settings.whisper_model}")
        
        # Load model in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        self.model = await loop.run_in_executor(
            None, 
            whisper.load_model, 
            self.settings.whisper_model,
            device=self.device
        )
        
        logger.info(f"Whisper model loaded on {self.device}")
    
    async def transcribe(self, audio_data: bytes) -> str:
        """
        Transcribe audio data to text.
        
        Args:
            audio_data: Raw audio bytes
            
        Returns:
            Transcribed text
        """
        try:
            # Convert bytes to numpy array
            audio_array = self._bytes_to_audio(audio_data)
            
            if audio_array is None or len(audio_array) == 0:
                return ""
            
            # Transcribe using Whisper
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                self._transcribe_audio,
                audio_array
            )
            
            return result.get("text", "").strip()
            
        except Exception as e:
            logger.error(f"ASR transcription error: {e}")
            return ""
    
    def _bytes_to_audio(self, audio_data: bytes) -> Optional[np.ndarray]:
        """Convert audio bytes to numpy array."""
        try:
            # Create temporary file
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
                temp_file.write(audio_data)
                temp_file.flush()
                
                # Load audio using whisper
                audio = whisper.load_audio(temp_file.name)
                return audio
                
        except Exception as e:
            logger.error(f"Audio conversion error: {e}")
            return None
    
    def _transcribe_audio(self, audio: np.ndarray) -> dict:
        """Transcribe audio array using Whisper."""
        try:
            # Use faster inference options for real-time processing
            options = {
                "language": "en",  # Assume English for now
                "task": "transcribe",
                "fp16": torch.cuda.is_available(),  # Use FP16 on GPU
                "beam_size": 1,  # Faster inference
                "best_of": 1,    # Faster inference
                "temperature": 0.0,  # Deterministic output
            }
            
            result = self.model.transcribe(audio, **options)
            return result
            
        except Exception as e:
            logger.error(f"Whisper transcription error: {e}")
            return {"text": ""}
    
    async def cleanup(self):
        """Cleanup ASR resources."""
        if self.model:
            del self.model
            torch.cuda.empty_cache() if torch.cuda.is_available() else None
        logger.info("ASR processor cleaned up")

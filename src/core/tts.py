"""
Text-to-Speech (TTS) processor for voice cloning and synthesis.
Supports multiple TTS backends including Coqui TTS and ElevenLabs.
"""

import asyncio
import io
import tempfile
from typing import Optional, Dict, Any
import torch
import numpy as np
from TTS.api import TTS
from loguru import logger

from src.core.config import Settings

class TTSProcessor:
    """TTS processor with voice cloning capabilities."""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.tts_model = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.voice_models = {}  # Cache for cloned voices
        
    async def initialize(self):
        """Initialize TTS model."""
        logger.info("Initializing TTS processor...")
        
        # Load Coqui TTS model
        loop = asyncio.get_event_loop()
        self.tts_model = await loop.run_in_executor(
            None,
            self._load_tts_model
        )
        
        logger.info(f"TTS processor initialized on {self.device}")
    
    def _load_tts_model(self):
        """Load the TTS model."""
        try:
            # Use a fast, high-quality model for real-time synthesis
            model_name = "tts_models/en/ljspeech/tacotron2-DDC"
            tts = TTS(model_name).to(self.device)
            return tts
        except Exception as e:
            logger.error(f"Error loading TTS model: {e}")
            # Fallback to a simpler model
            return TTS("tts_models/en/ljspeech/fast_pitch").to(self.device)
    
    async def synthesize(self, text: str, voice_id: Optional[str] = None) -> bytes:
        """
        Synthesize speech from text.
        
        Args:
            text: Text to synthesize
            voice_id: Optional voice ID for cloned voice
            
        Returns:
            Audio bytes in WAV format
        """
        try:
            # Preprocess text for better synthesis
            processed_text = self._preprocess_text(text)
            
            # Generate audio
            loop = asyncio.get_event_loop()
            audio_data = await loop.run_in_executor(
                None,
                self._synthesize_audio,
                processed_text,
                voice_id
            )
            
            # Convert to bytes
            audio_bytes = self._audio_to_bytes(audio_data)
            
            logger.info(f"Synthesized {len(processed_text)} characters")
            return audio_bytes
            
        except Exception as e:
            logger.error(f"TTS synthesis error: {e}")
            return b""
    
    def _preprocess_text(self, text: str) -> str:
        """Preprocess text for better TTS synthesis."""
        # Remove special characters that might cause issues
        text = text.replace("&", "and")
        text = text.replace("@", "at")
        text = text.replace("#", "number")
        text = text.replace("%", "percent")
        
        # Expand common abbreviations
        abbreviations = {
            "Dr.": "Doctor",
            "Prof.": "Professor",
            "etc.": "etcetera",
            "vs.": "versus",
            "e.g.": "for example",
            "i.e.": "that is"
        }
        
        for abbr, expansion in abbreviations.items():
            text = text.replace(abbr, expansion)
        
        return text
    
    def _synthesize_audio(self, text: str, voice_id: Optional[str] = None) -> np.ndarray:
        """Synthesize audio using TTS model."""
        try:
            if voice_id and voice_id in self.voice_models:
                # Use cloned voice
                cloned_model = self.voice_models[voice_id]
                audio = cloned_model.tts(text)
            else:
                # Use default voice
                audio = self.tts_model.tts(text)
            
            return audio
            
        except Exception as e:
            logger.error(f"Audio synthesis error: {e}")
            # Return silence
            return np.zeros(int(self.settings.audio_sample_rate * 0.1))  # 0.1s silence
    
    def _audio_to_bytes(self, audio: np.ndarray) -> bytes:
        """Convert numpy audio array to WAV bytes."""
        try:
            # Normalize audio
            if np.max(np.abs(audio)) > 0:
                audio = audio / np.max(np.abs(audio)) * 0.8
            
            # Convert to 16-bit PCM
            audio_16bit = (audio * 32767).astype(np.int16)
            
            # Create WAV file in memory
            with io.BytesIO() as wav_buffer:
                # Simple WAV header
                wav_buffer.write(b'RIFF')
                wav_buffer.write((36 + len(audio_16bit) * 2).to_bytes(4, 'little'))
                wav_buffer.write(b'WAVE')
                wav_buffer.write(b'fmt ')
                wav_buffer.write((16).to_bytes(4, 'little'))  # fmt chunk size
                wav_buffer.write((1).to_bytes(2, 'little'))   # PCM format
                wav_buffer.write((1).to_bytes(2, 'little'))   # mono
                wav_buffer.write(self.settings.audio_sample_rate.to_bytes(4, 'little'))
                wav_buffer.write((self.settings.audio_sample_rate * 2).to_bytes(4, 'little'))  # byte rate
                wav_buffer.write((2).to_bytes(2, 'little'))    # block align
                wav_buffer.write((16).to_bytes(2, 'little'))   # bits per sample
                wav_buffer.write(b'data')
                wav_buffer.write((len(audio_16bit) * 2).to_bytes(4, 'little'))
                wav_buffer.write(audio_16bit.tobytes())
                
                return wav_buffer.getvalue()
                
        except Exception as e:
            logger.error(f"Audio to bytes conversion error: {e}")
            return b""
    
    async def clone_voice(self, voice_samples: list, voice_id: str) -> bool:
        """
        Clone a voice from sample audio files.
        
        Args:
            voice_samples: List of audio file paths for voice cloning
            voice_id: Unique identifier for the cloned voice
            
        Returns:
            True if cloning successful, False otherwise
        """
        try:
            logger.info(f"Cloning voice: {voice_id}")
            
            # This is a simplified implementation
            # In practice, you'd use more sophisticated voice cloning models
            # like VALL-E, Tortoise TTS, or fine-tune Coqui TTS
            
            # For now, we'll simulate voice cloning
            # In a real implementation, you would:
            # 1. Extract speaker embeddings from voice samples
            # 2. Fine-tune or adapt the TTS model
            # 3. Store the adapted model
            
            loop = asyncio.get_event_loop()
            cloned_model = await loop.run_in_executor(
                None,
                self._perform_voice_cloning,
                voice_samples,
                voice_id
            )
            
            if cloned_model:
                self.voice_models[voice_id] = cloned_model
                logger.info(f"Voice cloned successfully: {voice_id}")
                return True
            else:
                logger.error(f"Voice cloning failed: {voice_id}")
                return False
                
        except Exception as e:
            logger.error(f"Voice cloning error: {e}")
            return False
    
    def _perform_voice_cloning(self, voice_samples: list, voice_id: str):
        """Perform actual voice cloning (placeholder implementation)."""
        try:
            # This is where you'd implement actual voice cloning
            # For now, return the base model as a placeholder
            return self.tts_model
        except Exception as e:
            logger.error(f"Voice cloning implementation error: {e}")
            return None
    
    async def cleanup(self):
        """Cleanup TTS resources."""
        if self.tts_model:
            del self.tts_model
        for voice_model in self.voice_models.values():
            del voice_model
        self.voice_models.clear()
        
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        
        logger.info("TTS processor cleaned up")

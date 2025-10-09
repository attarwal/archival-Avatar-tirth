"""
Utility functions for authentication, watermarking, and logging.
"""

import hashlib
import time
import uuid
from typing import Dict, Any
from loguru import logger
import sys
import os

def verify_consent(user_id: str, consent_data: Dict[str, Any]) -> bool:
    """
    Verify that user has given proper consent for avatar creation.
    
    Args:
        user_id: User identifier
        consent_data: Consent information including timestamps, scope, etc.
        
    Returns:
        True if consent is valid, False otherwise
    """
    try:
        # Check required consent fields
        required_fields = ["voice_cloning", "face_cloning", "data_processing", "timestamp"]
        
        for field in required_fields:
            if field not in consent_data:
                logger.warning(f"Missing consent field: {field} for user {user_id}")
                return False
        
        # Verify consent is recent (within last 30 days)
        consent_timestamp = consent_data.get("timestamp", 0)
        current_time = time.time()
        
        if current_time - consent_timestamp > 30 * 24 * 60 * 60:  # 30 days
            logger.warning(f"Consent expired for user {user_id}")
            return False
        
        # Verify consent scope
        if not all([
            consent_data.get("voice_cloning", False),
            consent_data.get("face_cloning", False),
            consent_data.get("data_processing", False)
        ]):
            logger.warning(f"Insufficient consent scope for user {user_id}")
            return False
        
        logger.info(f"Consent verified for user {user_id}")
        return True
        
    except Exception as e:
        logger.error(f"Consent verification error: {e}")
        return False

def generate_watermark() -> str:
    """
    Generate a digital watermark for AI-generated content.
    
    Returns:
        Watermark string containing metadata
    """
    try:
        watermark_data = {
            "type": "ai_generated",
            "timestamp": int(time.time()),
            "system": "avatar_teaching_agent",
            "version": "1.0.0",
            "id": str(uuid.uuid4())
        }
        
        # Create hash of watermark data
        watermark_string = f"AI_GEN:{watermark_data['timestamp']}:{watermark_data['id']}"
        watermark_hash = hashlib.sha256(watermark_string.encode()).hexdigest()[:16]
        
        return f"{watermark_string}:{watermark_hash}"
        
    except Exception as e:
        logger.error(f"Watermark generation error: {e}")
        return "AI_GEN:ERROR"

def setup_logger(name: str) -> logger:
    """
    Setup logger with appropriate configuration.
    
    Args:
        name: Logger name
        
    Returns:
        Configured logger instance
    """
    try:
        # Remove default handler
        logger.remove()
        
        # Add console handler
        logger.add(
            sys.stdout,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
            level="INFO"
        )
        
        # Add file handler
        log_file = os.getenv("LOG_FILE", "./logs/avatar_system.log")
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        
        logger.add(
            log_file,
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
            level="DEBUG",
            rotation="10 MB",
            retention="7 days"
        )
        
        return logger.bind(name=name)
        
    except Exception as e:
        print(f"Logger setup error: {e}")
        return logger

def validate_audio_format(audio_data: bytes) -> bool:
    """
    Validate audio data format and quality.
    
    Args:
        audio_data: Raw audio bytes
        
    Returns:
        True if audio format is valid, False otherwise
    """
    try:
        # Check minimum size
        if len(audio_data) < 1000:  # Minimum 1KB
            return False
        
        # Check for common audio headers
        audio_headers = [b'RIFF', b'ID3', b'OggS', b'fLaC']
        
        for header in audio_headers:
            if audio_data.startswith(header):
                return True
        
        # If no header found, assume it's raw audio data
        return True
        
    except Exception as e:
        logger.error(f"Audio validation error: {e}")
        return False

def validate_image_format(image_data: bytes) -> bool:
    """
    Validate image data format.
    
    Args:
        image_data: Raw image bytes
        
    Returns:
        True if image format is valid, False otherwise
    """
    try:
        # Check minimum size
        if len(image_data) < 1000:  # Minimum 1KB
            return False
        
        # Check for common image headers
        image_headers = [
            b'\xff\xd8\xff',  # JPEG
            b'\x89PNG\r\n\x1a\n',  # PNG
            b'GIF87a',  # GIF
            b'GIF89a',  # GIF
            b'BM',  # BMP
        ]
        
        for header in image_headers:
            if image_data.startswith(header):
                return True
        
        return False
        
    except Exception as e:
        logger.error(f"Image validation error: {e}")
        return False

def calculate_similarity_score(text1: str, text2: str) -> float:
    """
    Calculate similarity score between two texts.
    
    Args:
        text1: First text
        text2: Second text
        
    Returns:
        Similarity score between 0 and 1
    """
    try:
        # Simple word-based similarity (in practice, use more sophisticated methods)
        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())
        
        if not words1 and not words2:
            return 1.0
        
        if not words1 or not words2:
            return 0.0
        
        intersection = len(words1.intersection(words2))
        union = len(words1.union(words2))
        
        return intersection / union if union > 0 else 0.0
        
    except Exception as e:
        logger.error(f"Similarity calculation error: {e}")
        return 0.0

def format_duration(seconds: float) -> str:
    """
    Format duration in seconds to human-readable string.
    
    Args:
        seconds: Duration in seconds
        
    Returns:
        Formatted duration string
    """
    try:
        if seconds < 60:
            return f"{seconds:.1f}s"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            secs = seconds % 60
            return f"{minutes}m {secs:.1f}s"
        else:
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            return f"{hours}h {minutes}m"
            
    except Exception as e:
        logger.error(f"Duration formatting error: {e}")
        return "0s"

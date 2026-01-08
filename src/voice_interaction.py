"""Voice-activated interaction with the avatar - listens and responds with audio."""

import requests
import subprocess
import sys
import os
import time
import tempfile
import warnings
import numpy as np
from typing import Tuple, Optional
from src.config import settings
from src.rag.prompts import PERSONAS

# Suppress Whisper FP16 warning (harmless - CPU uses FP32)
warnings.filterwarnings("ignore", message="FP16 is not supported on CPU")

# Avatar window integration
try:
    from src.avatar_window import (
        avatar_start_speaking, 
        avatar_stop_speaking,
        avatar_speak_text,  # Main-thread TTS for macOS
        run_with_avatar,
        PYQT5_AVAILABLE
    )
    AVATAR_AVAILABLE = PYQT5_AVAILABLE
except ImportError:
    AVATAR_AVAILABLE = False
    print("⚠️  Avatar window not available (PyQt5 not installed)")


def record_audio(duration: float = 5.0) -> str:
    """
    Record audio from microphone.
    
    Args:
        duration: Recording duration in seconds
        
    Returns:
        Path to recorded audio file
    """
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError:
        print("Installing sounddevice and soundfile...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "sounddevice", "soundfile", "-q"])
        import sounddevice as sd
        import soundfile as sf
    
    sample_rate = 16000  # Whisper uses 16kHz
    
    print(f"🎤 Listening for {duration} seconds... (speak now)")
    sys.stdout.flush()
    
    # Record audio
    audio_data = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype='float32')
    sd.wait()  # Wait until recording is finished
    
    # Save to temporary file
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.wav')
    sf.write(temp_file.name, audio_data, sample_rate)
    
    print("✅ Recording complete")
    return temp_file.name


def detect_voice_activity(audio_chunk: np.ndarray, energy_threshold: float = 0.01, adaptive_threshold: Optional[float] = None, recent_speech_energy: Optional[float] = None) -> bool:
    """
    Advanced voice activity detection with adaptive thresholds and context awareness.
    Optimized to accurately detect when user stops speaking by comparing to recent speech levels.
    
    Args:
        audio_chunk: Audio data chunk (numpy array)
        energy_threshold: Base energy threshold for voice detection
        adaptive_threshold: Optional adaptive threshold (if None, uses base)
        recent_speech_energy: Average energy of recent speech chunks (for context-aware detection)
        
    Returns:
        True if voice activity detected, False otherwise
    """
    # Calculate RMS energy
    energy = np.sqrt(np.mean(audio_chunk ** 2))
    
    # Calculate dynamic range (difference between max and min)
    dynamic_range = np.max(audio_chunk) - np.min(audio_chunk)
    
    # Calculate zero-crossing rate (speech has more zero crossings than silence)
    zero_crossings = np.sum(np.abs(np.diff(np.sign(audio_chunk)))) / len(audio_chunk)
    
    # Use adaptive threshold if provided, otherwise use base
    threshold = adaptive_threshold if adaptive_threshold is not None else energy_threshold
    
    # Context-aware detection: if we have recent speech energy, use it for comparison
    if recent_speech_energy is not None and recent_speech_energy > 0:
        # Speech should be at least 30% of recent speech energy (handles natural volume variations)
        # This helps distinguish between natural pauses vs actual end of speech
        relative_threshold = recent_speech_energy * 0.3
        threshold = max(threshold, relative_threshold)
    
    # Speech detection: require sufficient energy AND (dynamic range OR zero-crossing rate)
    # Real speech has energy + variation
    # Silence has low energy and low variation
    has_energy = energy > threshold
    has_variation = dynamic_range > 0.015 or zero_crossings > 0.05
    
    is_speech = has_energy and has_variation
    
    return is_speech


def record_audio_continuous(silence_duration: float = 0.5, chunk_duration: float = 0.1, initial_chunk: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    """
    Record audio continuously until silence is detected (like Siri/Gemini Live).
    No hard time limit - stops naturally when you finish speaking.
    Uses Silero VAD for accurate voice activity detection.
    
    Args:
        silence_duration: Duration of silence (seconds) before stopping recording (0.5s for natural feel)
        chunk_duration: Duration of each audio chunk to analyze (seconds) - shorter = faster detection (0.1s = very responsive)
        initial_chunk: Optional initial audio chunk to include (e.g., from wake word detection)
        
    Returns:
        Audio data as numpy array (float32, 16kHz mono), or None if no speech detected
    """
    try:
        import sounddevice as sd
    except ImportError:
        print("Installing sounddevice...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "sounddevice", "-q"])
        import sounddevice as sd
    
    # Initialize Silero VAD if enabled
    vad_model = None
    if settings.use_vad:
        try:
            from silero_vad import load_silero_vad
            vad_model = load_silero_vad()
            print("✅ Silero VAD loaded")
        except ImportError:
            print("⚠️  Silero VAD not available, falling back to energy-based detection")
            print("   Install with: pip install silero-vad")
        except Exception as e:
            print(f"⚠️  Could not load Silero VAD: {e}, using energy-based detection")
    
    sample_rate = 16000  # Whisper uses 16kHz
    chunk_samples = int(chunk_duration * sample_rate)
    silence_chunks = int(silence_duration / chunk_duration)
    
    # Adaptive threshold: learn background noise level from first few chunks
    background_samples = []
    adaptive_threshold = None
    
    # Track recent speech energy for context-aware detection
    recent_speech_energies = []  # Rolling window of speech chunk energies
    max_recent_speech_window = 10  # Keep last 10 speech chunks
    
    print("🎤 Listening... (speak naturally, I'll stop when you're done)")
    sys.stdout.flush()
    
    audio_chunks = []
    silence_counter = 0
    has_speech = False
    chunk_count = 0
    last_speech_chunk = 0
    
    # Include initial chunk if provided (from wake word detection)
    if initial_chunk is not None:
        audio_chunks.append(initial_chunk)
        has_speech = True
        last_speech_chunk = 0
        print(".", end="", flush=True)  # Visual feedback
    
    # Start recording in a stream - no hard limit, stops naturally on silence
    with sd.InputStream(samplerate=sample_rate, channels=1, dtype='float32', blocksize=chunk_samples) as stream:
        while True:  # No hard limit - stops when silence is detected
            chunk, _ = stream.read(chunk_samples)
            chunk_count += 1
            
            # Skip recording if avatar is speaking (prevents feedback)
            global _is_speaking
            if _is_speaking:
                # Avatar is speaking - stop recording immediately
                if has_speech:
                    print("\n✅ Recording stopped (avatar is speaking)")
                    break
                continue  # Skip this chunk, don't record during TTS
            
            # Learn background noise level from first 5 chunks (before speech starts)
            if chunk_count <= 5 and not has_speech:
                background_samples.append(np.sqrt(np.mean(chunk.flatten() ** 2)))
                if chunk_count == 5:
                    # Set adaptive threshold to 2x background noise (more sensitive)
                    adaptive_threshold = max(0.008, np.mean(background_samples) * 2)
                    print(f"🔧 Adaptive threshold: {adaptive_threshold:.4f}")
            
            # Calculate current chunk energy
            chunk_energy = np.sqrt(np.mean(chunk.flatten() ** 2))
            
            # Calculate average of recent speech energy for context-aware detection
            recent_speech_energy = np.mean(recent_speech_energies) if recent_speech_energies else None
            
            # Check for voice activity - use Silero VAD if available, else fallback to energy-based
            if vad_model is not None:
                try:
                    # Silero VAD expects (samples,) shape and sample rate
                    chunk_flat = chunk.flatten()
                    # Silero VAD works on chunks, returns probability
                    speech_prob = vad_model(chunk_flat, sample_rate)
                    is_speaking = speech_prob >= settings.vad_threshold
                except Exception as e:
                    # Fallback to energy-based if VAD fails
                    is_speaking = detect_voice_activity(
                        chunk.flatten(), 
                        adaptive_threshold=adaptive_threshold,
                        recent_speech_energy=recent_speech_energy
                    )
            else:
                # Energy-based fallback
                is_speaking = detect_voice_activity(
                    chunk.flatten(), 
                    adaptive_threshold=adaptive_threshold,
                    recent_speech_energy=recent_speech_energy
                )
            
            if is_speaking:
                has_speech = True
                silence_counter = 0
                last_speech_chunk = chunk_count
                audio_chunks.append(chunk)
                
                # Track speech energy for context-aware silence detection
                recent_speech_energies.append(chunk_energy)
                if len(recent_speech_energies) > max_recent_speech_window:
                    recent_speech_energies.pop(0)  # Keep rolling window
                
                print(".", end="", flush=True)  # Visual feedback
            else:
                if has_speech:
                    # We've had speech, now counting silence
                    silence_counter += 1
                    
                    # Only include minimal trailing silence (just 1 chunk)
                    if silence_counter == 1:
                        audio_chunks.append(chunk)  # Include first silence chunk only
                        print(" [done]", end="", flush=True)  # Immediate feedback
                    
                    # Stop as soon as we hit the silence threshold
                    # This happens naturally when you finish speaking
                    if silence_counter >= silence_chunks:
                        print(f"\n✅ Got it! (detected {silence_duration}s of silence)")
                        break
                # If no speech yet, keep waiting (don't accumulate chunks)
    
    if not has_speech:
        print("\n⚠️  No speech detected")
        return None
    
    # Trim excessive trailing silence (keep only ~0.6 seconds of trailing silence)
    # We already limited this during recording, but double-check
    max_trailing_silence_chunks = 2
    while len(audio_chunks) > 0:
        # Check if last chunk is likely silence
        last_chunk = audio_chunks[-1]
        if not detect_voice_activity(last_chunk.flatten()):
            if len(audio_chunks) > last_speech_chunk + max_trailing_silence_chunks:
                audio_chunks.pop()
            else:
                break
        else:
            break
    
    # Concatenate all chunks
    audio_data = np.concatenate(audio_chunks, axis=0)
    
    # Ensure float32 format and proper shape
    if audio_data.dtype != np.float32:
        audio_data = audio_data.astype(np.float32)
    
    # Normalize if needed
    if audio_data.max() > 1.0:
        audio_data = audio_data / 32768.0
    
    # Return audio data directly (no temp file)
    return audio_data


def detect_attention_seeking_sound(audio_chunk: np.ndarray, recent_energy_history: list = None) -> bool:
    """
    IMPROVEMENT #1: Sound-based wake detection (not text-based).
    Detects if audio sounds like someone trying to get attention.
    
    Humans respond to attention-seeking sounds, not perfect transcription.
    
    Args:
        audio_chunk: Audio data chunk
        recent_energy_history: Recent energy levels for context
        
    Returns:
        True if audio sounds like attention-seeking (e.g., "hey", "hi", calling out)
    """
    # Calculate energy and patterns
    energy = np.sqrt(np.mean(audio_chunk ** 2))
    zero_crossings = np.sum(np.abs(np.diff(np.sign(audio_chunk)))) / len(audio_chunk)
    dynamic_range = np.max(audio_chunk) - np.min(audio_chunk)
    
    # Attention-seeking sounds have:
    # - Moderate to high energy (not silence, not too loud)
    # - Higher zero-crossing rate (speech-like)
    # - Some dynamic range (not flat)
    has_energy = energy > 0.01
    has_speech_like_pattern = zero_crossings > 0.05
    has_variation = dynamic_range > 0.015
    
    # Context-aware: if we've been hearing speech, this might be continuation
    if recent_energy_history and len(recent_energy_history) > 0:
        avg_recent = np.mean(recent_energy_history)
        # If recent energy was high, lower threshold (conversation in progress)
        if avg_recent > 0.02:
            has_energy = energy > avg_recent * 0.3  # 30% of recent level
    
    is_attention_seeking = has_energy and (has_speech_like_pattern or has_variation)
    
    return is_attention_seeking


def detect_wake_word(active_persona_keys: list = None, max_wait_time: float = 30.0) -> Tuple[bool, str, Optional[np.ndarray]]:
    """
    IMPROVED: Human-like wake word detection.
    
    Changes:
    1. Sound-based detection first (not text-based)
    2. Minimum listening commitment (waits for complete phrases)
    3. Lower standards (accepts fuzzy/partial matches)
    4. Immediate visual feedback (before full transcription)
    5. Accepts name variations (alex, alexis, etc.)
    6. Conversational forgiveness (acknowledges and clarifies)
    
    Args:
        active_persona_keys: List of persona keys that are currently active (if None, checks all)
        max_wait_time: Maximum time to wait for wake word (seconds)
        
    Returns:
        Tuple of (detected: bool, detected_persona_key: str, audio_chunk: Optional[np.ndarray])
        If detected, returns the persona key and the audio chunk containing the wake word
    """
    global _is_speaking
    
    # Don't listen for wake words while avatar is speaking (prevents feedback loop)
    if _is_speaking:
        # Wait a bit and check again (avatar might finish speaking)
        time.sleep(0.5)
        if _is_speaking:
            return False, active_persona_keys[0] if active_persona_keys else "tocqueville", None
    
    # IMPROVEMENT #3 & #5: Lower standards + Accept variations
    # Map persona to wake words with fuzzy matching support
    wake_word_map = {
        "tocqueville": {
            "exact": ["hey alexis", "hey tocqueville"],
            "fuzzy": ["alexis", "alex", "tocqueville", "toc"],  # Accept partial names
            "attention_words": ["hey", "hi", "hello"]  # Sound-based triggers
        },
        "weber": {
            "exact": ["hey weber", "hey max"],
            "fuzzy": ["weber", "max"],
            "attention_words": ["hey", "hi", "hello"]
        },
        "kant": {
            "exact": ["hey immanuel", "hey kant"],
            "fuzzy": ["immanuel", "emmanuel", "kant"],
            "attention_words": ["hey", "hi", "hello"]
        },
    }
    
    # Filter to only active personas if specified
    if active_persona_keys:
        wake_word_map = {k: v for k, v in wake_word_map.items() if k in active_persona_keys}
    
    # Build comprehensive matching lists
    all_wake_words = {}  # For exact matching
    all_fuzzy_names = {}  # For fuzzy matching
    for p_key, patterns in wake_word_map.items():
        for word in patterns["exact"]:
            all_wake_words[word] = p_key
        for name in patterns["fuzzy"]:
            all_fuzzy_names[name.lower()] = p_key
    
    # Get display wake words (first one from each active persona)
    display_wake_words = [wake_word_map.get(k, ["hey"])[0] for k in (active_persona_keys or list(wake_word_map.keys()))]
    
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError:
        print("Installing sounddevice and soundfile...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "sounddevice", "soundfile", "-q"])
        import sounddevice as sd
        import soundfile as sf
    
    sample_rate = 16000
    chunk_duration = 1.5  # Check every 1.5 seconds (faster, less likely to cut off words)
    chunk_samples = int(chunk_duration * sample_rate)
    max_chunks = int(max_wait_time / chunk_duration)
    
    # Buffer to handle wake words split across chunks
    audio_buffer = []
    buffer_max_chunks = 3  # Keep last 3 chunks in buffer
    potential_hey_detected = False  # Track if we detected "hey" in previous chunk
    hey_chunk_buffer = []  # Store chunks after "hey" detection
    
    wake_word_display = " or ".join(display_wake_words[:2])  # Show first 2
    if len(display_wake_words) > 2:
        wake_word_display += f" or ... ({len(display_wake_words)} total)"
    print(f"👂 Listening for wake word... (say '{wake_word_display}' to activate)")
    sys.stdout.flush()
    
    # Load faster-whisper model (cache it)
    if not hasattr(detect_wake_word, '_model'):
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            print("Installing faster-whisper...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "faster-whisper", "-q"])
            from faster_whisper import WhisperModel
        
        print("📥 Loading faster-whisper model for wake word detection...")
        # Use base model for better accuracy (still fast enough for wake words)
        detect_wake_word._model = WhisperModel("base", device="cpu", compute_type="int8")
    
    model = detect_wake_word._model
    
    # IMPROVEMENT #2: Minimum listening commitment
    # Track when speech starts - commit to listening for minimum time
    speech_start_time = None
    min_listening_duration = 1.5  # Commit to listening for at least 1.5 seconds once speech starts
    recent_energy_history = []  # For sound-based detection
    
    # IMPROVEMENT #4: Visual feedback callback (will be set by caller if needed)
    visual_feedback_callback = None
    
    # Listen in chunks and check for wake word
    with sd.InputStream(samplerate=sample_rate, channels=1, dtype='float32', blocksize=chunk_samples) as stream:
        for chunk_num in range(max_chunks):
            chunk, _ = stream.read(chunk_samples)
            chunk_flat = chunk.flatten()
            current_time = time.time()
            
            # IMPROVEMENT #1: Sound-based detection first
            # Check if this sounds like attention-seeking (before transcription)
            energy = np.sqrt(np.mean(chunk_flat ** 2))
            recent_energy_history.append(energy)
            if len(recent_energy_history) > 5:
                recent_energy_history.pop(0)
            
            is_attention_seeking = detect_attention_seeking_sound(chunk_flat, recent_energy_history)
            
            # Track speech start for minimum commitment
            if is_attention_seeking and speech_start_time is None:
                speech_start_time = current_time
                print("👂 Detected attention-seeking sound...")
            
            # IMPROVEMENT #2: Don't stop listening just because of short pause
            # Continue listening if we're within minimum commitment period
            if speech_start_time is not None:
                elapsed = current_time - speech_start_time
                if elapsed < min_listening_duration:
                    # Still in minimum commitment period - keep listening even if pause detected
                    is_attention_seeking = True
            
            # Add to buffer (for handling split wake words)
            audio_buffer.append(chunk)
            if len(audio_buffer) > buffer_max_chunks:
                audio_buffer.pop(0)
            
            # If we detected "hey" in previous chunk, add this chunk to the "hey" buffer
            if potential_hey_detected:
                hey_chunk_buffer.append(chunk)
                if len(hey_chunk_buffer) > 2:  # Check up to 2 chunks after "hey"
                    hey_chunk_buffer.pop(0)
            
            # IMPROVEMENT #1: Only transcribe if sound-based detection suggests attention-seeking
            # OR if we're in minimum commitment period
            should_transcribe = is_attention_seeking or (speech_start_time is not None and 
                                                         (current_time - speech_start_time) < min_listening_duration)
            
            # Check if there's any voice activity (for transcription trigger)
            if should_transcribe and detect_voice_activity(chunk_flat):
                # Always try transcribing combined buffered audio first (handles split wake words better)
                text = ""
                combined_audio = None
                
                if potential_hey_detected:
                    # Combine "hey" chunk(s) with current chunk(s)
                    if len(hey_chunk_buffer) > 0:
                        # Combine stored "hey" chunk with current buffered chunks
                        all_chunks = hey_chunk_buffer + audio_buffer[-1:]  # "hey" chunk + current chunk
                        combined_audio = np.concatenate(all_chunks, axis=0)
                    else:
                        # Fallback: use current buffer
                        combined_audio = np.concatenate(audio_buffer[-2:], axis=0) if len(audio_buffer) >= 2 else chunk
                elif len(audio_buffer) >= 2:
                    # Combine last 2-3 chunks to catch split wake words
                    combined_audio = np.concatenate(audio_buffer[-2:], axis=0)
                else:
                    combined_audio = chunk
                
                try:
                    # Use faster-whisper or openai-whisper for transcription
                    audio_flat = combined_audio.flatten()
                    if audio_flat.dtype != np.float32:
                        audio_flat = audio_flat.astype(np.float32)
                    if audio_flat.max() > 1.0:
                        audio_flat = audio_flat / 32768.0
                    
                    # Check if it's faster-whisper or openai-whisper
                    if hasattr(model, 'transcribe') and callable(getattr(model, 'transcribe', None)):
                        # faster-whisper
                        segments, info = model.transcribe(
                            audio_flat,
                            beam_size=5,
                            language="en",
                            vad_filter=False  # Don't use VAD for wake word detection
                        )
                        # Concatenate segments
                        text_parts = []
                        for segment in segments:
                            text_parts.append(segment.text)
                        text = " ".join(text_parts).strip().lower()
                    else:
                        # openai-whisper fallback
                        result = model.transcribe(audio_flat, language="en", temperature=0.0, beam_size=5)
                        text = result["text"].strip().lower()
                    
                    if len(audio_buffer) >= 2 or potential_hey_detected:
                        print(f"🔍 (using buffered audio)")
                    
                    # Normalize text - remove punctuation and extra spaces
                    import re
                    text_normalized = re.sub(r'[^\w\s]', '', text)  # Remove punctuation
                    text_normalized = ' '.join(text_normalized.split())  # Normalize whitespace
                    text_lower = text_normalized.lower()
                    
                    # Filter out obvious hallucinations/repeated text BEFORE processing
                    # This prevents wasting time on wake word detection for hallucinations
                    words_list = text_lower.split()
                    
                    # Early hallucination detection: check for repetitive patterns
                    if len(words_list) > 3:
                        # Check for excessive repetition (hallucination indicator)
                        unique_words = len(set(words_list))
                        repetition_ratio = unique_words / len(words_list) if len(words_list) > 0 else 1.0
                        if repetition_ratio < 0.5:  # Less than 50% unique words = likely hallucination
                            print(f"⚠️  Filtered out likely hallucination (repetition ratio: {repetition_ratio:.2f})")
                            continue
                        
                        # Check for specific repeated phrases (like "i'm sorry" or "i don't know")
                        if len(set(words_list[:10])) < 4:  # First 10 words have less than 4 unique = likely repetition
                            print(f"⚠️  Filtered out likely hallucination (repeated phrase)")
                            continue
                        
                        # Check for common hallucination patterns
                        common_hallucinations = [
                            "i'm sorry", "im sorry", "i dont know", "i don't know",
                            "i'm sorry i'm sorry", "sorry sorry sorry"
                        ]
                        text_for_check = ' '.join(words_list[:5])  # Check first 5 words
                        if any(pattern in text_for_check for pattern in common_hallucinations):
                            # Count how many times the pattern repeats
                            first_word = words_list[0] if words_list else ""
                            if words_list.count(first_word) > len(words_list) * 0.3:  # Same word >30% of time
                                print(f"⚠️  Filtered out likely hallucination (repetitive pattern)")
                                continue
                    
                    # Debug: show what was transcribed (only if not a hallucination)
                    if text:
                        print(f"\n🔍 Heard: '{text}'")
                    
                    # Check if we just detected "hey" alone (potential start of wake word)
                    if not potential_hey_detected:
                        words = text_lower.split()
                        # Check if we have just "hey" or "hey" with minimal other words
                        if "hey" in words:
                            # Count non-filler words
                            non_filler = [w for w in words if w not in ["hey", "hi", "the", "a", "an", "is", "are", ""]]
                            if len(non_filler) == 0:  # Only "hey", no name yet
                                # Detected "hey" - might be start of wake word, store this chunk and check next
                                potential_hey_detected = True
                                # Store the combined audio that contains "hey"
                                hey_chunk_buffer = [combined_audio] if combined_audio is not None else [chunk]
                                print("🔍 Detected 'hey', checking for name...")
                                continue  # Skip to next chunk to look for name
                    
                    # Helper function for name matching (handles transcription variations)
                    def matches_name(transcribed_name: str, target_name: str) -> bool:
                        """Check if transcribed name matches target, handling common errors."""
                        transcribed_name = transcribed_name.lower().strip()
                        target_name = target_name.lower().strip()
                        
                        # Exact match
                        if transcribed_name == target_name:
                            return True
                        
                        # Remove punctuation and normalize
                        import re
                        transcribed_clean = re.sub(r'[^\w]', '', transcribed_name)
                        target_clean = re.sub(r'[^\w]', '', target_name)
                        
                        if transcribed_clean == target_clean:
                            return True
                        
                        # Handle common transcription errors
                        name_variations = {
                            "alexis": ["alexes", "alexus", "alexi", "a lxs", "a-l-x's", "alex"],
                            "immanuel": ["immanuel", "emmanuel", "emanuel", "immanuell", "emanuell"],
                            "kant": ["kant", "cant", "kantt"],
                            "weber": ["weber", "webber"],
                            "tocqueville": ["tocqueville", "tocquevill", "tocquevile"],
                        }
                        
                        if target_name in name_variations:
                            if transcribed_clean in name_variations[target_name]:
                                return True
                            # Check if transcribed name starts with target (handles "alexes" -> "alexis")
                            if transcribed_clean.startswith(target_clean[:4]) or target_clean.startswith(transcribed_clean[:4]):
                                return True
                        
                        # Phonetic similarity: "emmanuel" vs "immanuel" (same pronunciation, different spelling)
                        # These sound the same, so check if they're similar enough
                        if len(transcribed_clean) >= 6 and len(target_clean) >= 6:
                            # Check if they share the same core (last 6 chars match) - "manuel" matches
                            if transcribed_clean[-6:] == target_clean[-6:] or target_clean[-6:] == transcribed_clean[-6:]:
                                return True
                            # Check if they match except for first letter (e/i are phonetically similar)
                            if (transcribed_clean[1:] == target_clean[1:] or 
                                target_clean[1:] == transcribed_clean[1:]):
                                return True
                            # Check if first 6 chars match (handles "emmanuel" -> "immanuel")
                            if transcribed_clean[:6] == target_clean[:6] or target_clean[:6] == transcribed_clean[:6]:
                                return True
                        
                        return False
                    
                    # IMPROVEMENT #3 & #5: Lower standards + Accept variations
                    # Check for wake words with fuzzy matching
                    # First try exact matches, then fuzzy matches
                    
                    # Try exact wake word phrases first
                    for wake_word, detected_persona in all_wake_words.items():
                        wake_word_lower = wake_word.lower().strip()
                        wake_parts = wake_word_lower.split()
                        
                        if len(wake_parts) >= 2:
                            # Two-word wake word: "hey alexis"
                            # Check if "hey" is present
                            if "hey" in text_lower or "hi" in text_lower:
                                words = text_lower.split()
                                # Find "hey" position
                                try:
                                    hey_idx = words.index("hey") if "hey" in words else words.index("hi")
                                    # Check if name appears within 2 words after "hey"
                                    for i in range(hey_idx + 1, min(hey_idx + 4, len(words))):
                                        if matches_name(words[i], wake_parts[1]):
                                            # IMPROVEMENT #4: Immediate visual feedback
                                            if visual_feedback_callback:
                                                try:
                                                    visual_feedback_callback(detected_persona)
                                                except:
                                                    pass
                                            print(f"\n✅ Wake word detected: '{wake_word}' (matched '{words[i]}' as '{wake_parts[1]}') → {detected_persona}")
                                            return_chunk = combined_audio if combined_audio is not None else chunk
                                            return True, detected_persona, return_chunk
                                except (ValueError, IndexError):
                                    pass
                            
                            # Also try exact phrase match
                            if wake_word_lower in text_lower:
                                words = text_lower.split()
                                try:
                                    idx1 = words.index(wake_parts[0])
                                    idx2 = next((i for i, w in enumerate(words) if matches_name(w, wake_parts[1])), None)
                                    if idx2 is not None and abs(idx1 - idx2) <= 2:
                                        # IMPROVEMENT #4: Immediate visual feedback
                                        if visual_feedback_callback:
                                            try:
                                                visual_feedback_callback(detected_persona)
                                            except:
                                                pass
                                        print(f"\n✅ Wake word detected: '{wake_word}' → {detected_persona}")
                                        return_chunk = combined_audio if combined_audio is not None else chunk
                                        return True, detected_persona, return_chunk
                                except ValueError:
                                    pass
                        else:
                            # Single word wake word (just the name)
                            words = text_lower.split()
                            for word in words:
                                if matches_name(word, wake_word_lower):
                                    # IMPROVEMENT #4: Immediate visual feedback
                                    if visual_feedback_callback:
                                        try:
                                            visual_feedback_callback(detected_persona)
                                        except:
                                            pass
                                    print(f"\n✅ Wake word detected: '{wake_word}' → {detected_persona}")
                                    return_chunk = combined_audio if combined_audio is not None else chunk
                                    return True, detected_persona, return_chunk
                    
                    # IMPROVEMENT #3: Fuzzy matching - check if any name appears with attention word nearby
                    # This handles cases like "hey... uh... alex?" or "alex?" or just "alexis"
                    words = text_lower.split()
                    has_attention_word = any(w in ["hey", "hi", "hello"] for w in words)
                    
                    # Check if any fuzzy name appears (even without exact "hey name" pattern)
                    for fuzzy_name, detected_persona in all_fuzzy_names.items():
                        # Check if name appears in text
                        for word in words:
                            if matches_name(word, fuzzy_name):
                                # If we have attention word nearby OR name is at start (likely addressing)
                                name_idx = words.index(word)
                                attention_nearby = has_attention_word and any(
                                    abs(words.index(att) - name_idx) <= 3 
                                    for att in ["hey", "hi", "hello"] 
                                    if att in words
                                )
                                name_at_start = name_idx <= 2  # Name in first 2 words
                                
                                if attention_nearby or name_at_start:
                                    # IMPROVEMENT #4: Immediate visual feedback
                                    if visual_feedback_callback:
                                        try:
                                            visual_feedback_callback(detected_persona)
                                        except:
                                            pass
                                    print(f"\n✅ Wake word detected (fuzzy): '{word}' ≈ '{fuzzy_name}' → {detected_persona}")
                                    return_chunk = combined_audio if combined_audio is not None else chunk
                                    return True, detected_persona, return_chunk
                    
                    # If we were waiting for name after "hey", check if name appeared
                    if potential_hey_detected:
                        # Check if any persona name appears in this chunk (with variation matching)
                        persona_name_map = {
                            "alexis": "tocqueville",
                            "tocqueville": "tocqueville",
                            "immanuel": "kant",
                            "kant": "kant",
                            "weber": "weber",
                            "max": "weber",
                        }
                        
                        words = text_lower.split()
                        for word in words:
                            # Try exact match first
                            if word in persona_name_map:
                                detected_persona = persona_name_map[word]
                                if not active_persona_keys or detected_persona in active_persona_keys:
                                    final_chunk = np.concatenate(hey_chunk_buffer, axis=0) if len(hey_chunk_buffer) > 0 else (combined_audio if combined_audio is not None else chunk)
                                    print(f"\n✅ Wake word detected (split): 'hey {word}' → {detected_persona}")
                                    return True, detected_persona, final_chunk
                            
                            # Try variation matching
                            for name_key, persona_key in persona_name_map.items():
                                if matches_name(word, name_key):
                                    detected_persona = persona_key
                                    if not active_persona_keys or detected_persona in active_persona_keys:
                                        final_chunk = np.concatenate(hey_chunk_buffer, axis=0) if len(hey_chunk_buffer) > 0 else (combined_audio if combined_audio is not None else chunk)
                                        print(f"\n✅ Wake word detected (split, variation): 'hey {word}' ≈ '{name_key}' → {detected_persona}")
                                        return True, detected_persona, final_chunk
                        
                        # If we've checked 2 chunks after "hey" and no name, reset
                        if len(hey_chunk_buffer) >= 2:
                            potential_hey_detected = False
                            hey_chunk_buffer = []
                        
                except Exception as e:
                    # If transcription fails, continue listening
                    print(f"⚠️  Transcription error: {e}")
                    pass
            
            # Small visual feedback (every 5 chunks = 10 seconds)
            if chunk_num % 5 == 0 and chunk_num > 0:
                print(".", end="", flush=True)
    
    print("\n⚠️  Wake word not detected (continuing to listen...)")
    return False, active_persona_keys[0] if active_persona_keys else "tocqueville", None


def transcribe_audio(audio_data: np.ndarray, sample_rate: int = 16000) -> str:
    """
    Transcribe audio using faster-whisper (high-performance Whisper implementation).
    Accepts audio data directly (no temp files needed).
    
    Args:
        audio_data: Audio data as numpy array (float32, mono, 16kHz)
        sample_rate: Sample rate of audio (default 16000)
        
    Returns:
        Transcribed text
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("Installing faster-whisper...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "faster-whisper", "-q"])
        from faster_whisper import WhisperModel
    
    print("🔄 Transcribing...")
    sys.stdout.flush()
    
    # Load faster-whisper model (cache it to avoid reloading)
    if not hasattr(transcribe_audio, '_model'):
        print(f"📥 Loading faster-whisper model '{settings.whisper_model}' (first time only, may take a moment)...")
        # Use device="cpu" for Apple Silicon (Metal support can be added later)
        # For Apple Silicon, you can use device="cpu" with compute_type="int8" for speed
        transcribe_audio._model = WhisperModel(
            settings.whisper_model, 
            device="cpu",
            compute_type="int8"  # Faster on CPU, good quality
        )
    
    model = transcribe_audio._model
    
    # Ensure audio is in correct format
    if audio_data.dtype != np.float32:
        audio_data = audio_data.astype(np.float32)
    
    # Ensure mono
        if len(audio_data.shape) > 1:
            audio_data = np.mean(audio_data, axis=1)
    
    # Normalize if needed
    if audio_data.max() > 1.0:
        audio_data = audio_data / 32768.0
    
    # Transcribe using faster-whisper or openai-whisper
    try:
        # Check if it's faster-whisper or openai-whisper
        if hasattr(model, 'transcribe') and not hasattr(model.transcribe, '__self__'):
            # faster-whisper - transcribe returns (segments, info)
            segments, info = model.transcribe(audio_data, beam_size=5, language="en")
            # Concatenate segments
            text_parts = []
            for segment in segments:
                text_parts.append(segment.text)
            text = " ".join(text_parts).strip()
        else:
            # openai-whisper fallback - transcribe returns dict
            result = model.transcribe(audio_data, language="en")
            text = result["text"].strip()
    except Exception as e:
        raise RuntimeError(f"Transcription failed: {e}")
    
    return text


def listen_for_question(active_persona_keys: list = None, require_wake_word: bool = True) -> Tuple[str, str]:
    """
    Listen for user's question using microphone and Whisper ASR.
    Can either wait for wake word first, or listen directly (active conversation mode).
    
    Args:
        active_persona_keys: List of persona keys that are active (if None, uses ["tocqueville"])
        require_wake_word: If True, waits for wake word first. If False, listens directly (active mode).
    
    Returns:
        Tuple of (transcribed_text: str, detected_persona_key: str)
        The detected_persona_key is the persona whose wake word was detected (or first active persona if not requiring wake word)
    """
    if active_persona_keys is None:
        active_persona_keys = ["tocqueville"]
    
    if require_wake_word:
        # Step 1: Wait for wake word (returns detected persona and audio chunk)
        print("👂 Listening for wake word...")
        detected, detected_persona, wake_word_chunk = detect_wake_word(active_persona_keys)
        if not detected:
            print("⚠️  Wake word not detected")
            return "", active_persona_keys[0] if active_persona_keys else "tocqueville"
        
        print(f"✅ Wake word detected for {detected_persona}")
        
        # Step 2: Record continuously until silence (include wake word chunk)
        audio_data = record_audio_continuous(silence_duration=0.5, chunk_duration=0.1, initial_chunk=wake_word_chunk)
    else:
        # Active conversation mode: listen directly without wake word
        print("👂 Listening...")
        detected_persona = active_persona_keys[0] if active_persona_keys else "tocqueville"
        audio_data = record_audio_continuous(silence_duration=0.5, chunk_duration=0.1, initial_chunk=None)
    
    if audio_data is None:
        print("⚠️  No audio recorded")
        return "", detected_persona
    
    # Step 3: Transcribe (using in-memory audio data, no temp files)
    print("🔄 Transcribing audio...")
    question = transcribe_audio(audio_data, sample_rate=16000)
    
    if question:
        print(f"📝 Raw transcription: '{question}'")
        # Remove wake word from the beginning if present (only if we required wake word)
        if require_wake_word:
            wake_word_map = {
                "tocqueville": ["hey alexis", "hey tocqueville", "alexis"],
                "weber": ["hey weber", "hey max", "weber"],
                "kant": ["hey immanuel", "hey kant", "immanuel"],
            }
            wake_words = wake_word_map.get(detected_persona.lower(), ["hey alexis"])
            
            question_lower = question.lower()
            for wake_word in wake_words:
                if question_lower.startswith(wake_word):
                    # Remove wake word and clean up
                    question = question[len(wake_word):].strip()
                    # Remove any leading punctuation or whitespace
                    question = question.lstrip(".,!?;: ")
                    break
        
        print(f"💬 You said: {question}")
    else:
        print("⚠️  No speech detected. Try speaking louder or closer to the microphone.")
    
    return question, detected_persona


# Global variable to store selected voice ID
_selected_voice_id = None

# Global flag to prevent listening during TTS (prevents audio feedback loop)
_is_speaking = False

def get_and_speak_response(question: str, persona_key: str = "tocqueville", avatar_window=None):
    """
    Get answer and speak it directly (live interaction) - streaming for instant response.
    Integrates with avatar window to show speaking animation.
    
    Args:
        question: User's question
        persona_key: Persona key to respond as
        avatar_window: Optional AvatarWindow instance to use for this response
    """
    global _selected_voice_id, _is_speaking  # Declare global at the start
    
    # Set speaking flag to prevent wake word detection during TTS
    _is_speaking = True
    
    from src.tts.synthesizer import speak_text
    from src.rag.streaming_answerer import synthesize_answer_streaming
    
    persona_name = PERSONAS[persona_key]['name']
    persona = {"key": persona_key, "name": persona_name}
    
    print(f"\n💬 {persona_name} is responding...")
    sys.stdout.flush()
    
    # Stream response and speak as we get it (like real conversation)
    try:
        full_answer = ""
        sentence_buffer = ""
        import re
        
        # Start speaking as soon as we have a sentence
        for chunk in synthesize_answer_streaming(question, persona, mode="avatar"):
            full_answer += chunk
            sentence_buffer += chunk
            
            # When we have a complete sentence (ends with . ! ?), speak it immediately
            sentences = re.split(r'([.!?]\s+)', sentence_buffer)
            
            if len(sentences) > 2:  # We have at least one complete sentence
                complete_sentence = "".join(sentences[:-2])  # All but last incomplete
                if complete_sentence.strip():
                    # Speak with animation (uses main-thread TTS on macOS)
                    if avatar_window:
                        # Use specific avatar window
                        avatar_window._speaking_complete.clear()
                        avatar_window.signals.speak_text.emit(complete_sentence.strip(), _selected_voice_id or "")
                        avatar_window._speaking_complete.wait(timeout=60)
                    elif AVATAR_AVAILABLE:
                        avatar_speak_text(complete_sentence.strip(), _selected_voice_id or "")
                    else:
                        try:
                            speak_text(complete_sentence.strip(), voice_gender="male", voice_id=_selected_voice_id, use_gtts=False)
                        except:
                            pass
                
                # Keep the incomplete part
                sentence_buffer = "".join(sentences[-2:])
        
        # Speak any remaining text
        if sentence_buffer.strip():
            if avatar_window:
                avatar_window._speaking_complete.clear()
                avatar_window.signals.speak_text.emit(sentence_buffer.strip(), _selected_voice_id or "")
                avatar_window._speaking_complete.wait(timeout=60)
            elif AVATAR_AVAILABLE:
                avatar_speak_text(sentence_buffer.strip(), _selected_voice_id or "")
            else:
                try:
                    speak_text(sentence_buffer.strip(), voice_gender="male", voice_id=_selected_voice_id, use_gtts=False)
                except:
                    pass
        
        print(f"\n✅ {persona_name} finished speaking.")
        
    except Exception as e:
        # Make sure flag is reset on error
        _is_speaking = False
        # Make sure avatar stops on error
        if avatar_window:
            avatar_window.signals.stop_speaking.emit()
        elif AVATAR_AVAILABLE:
            avatar_stop_speaking()
        
        # Check if it's an Ollama connection error
        error_str = str(e).lower()
        if "connection refused" in error_str or "ollama" in error_str:
            print(f"❌ Ollama connection error: {e}")
            print("   Make sure Ollama is running: ollama serve")
        else:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
    finally:
        # Always reset speaking flag when done (allows wake word detection to resume)
        _is_speaking = False




def voice_loop():
    """Voice conversation loop - runs in background thread when avatar is active."""
    global _selected_voice_id
    
    # Initialize vector DB for faster retrieval
    from src.rag.retriever import initialize_vector_db
    initialize_vector_db()
    
    # Wait a moment for avatar window to fully initialize
    time.sleep(1)
    
    # Use Reed as default American male voice
    from src.tts.synthesizer import get_american_male_voices
    voices = get_american_male_voices()
    
    # Find Reed voice
    selected_voice_id = None
    for voice in voices:
        if 'reed' in voice['name'].lower():
            selected_voice_id = voice['id']
            break
    
    # Fallback to first available if Reed not found
    if not selected_voice_id and voices:
        selected_voice_id = voices[0]['id']
    
    _selected_voice_id = selected_voice_id
    
    if selected_voice_id:
        print(f"✅ Using voice: Reed (American male voice)")
    
    persona = "tocqueville"
    persona_name = PERSONAS[persona]['name']
    print(f"\n🎤 Current avatar: {persona_name}")
    print(f"\n💬 You are now in a voice conversation with {persona_name}.")
    print("   - Speak your questions naturally")
    print("   - The avatar will listen and respond by speaking")
    print("   - Press Ctrl+C to exit\n")
    print("=" * 70)
    
    while True:
        try:
            # Listen for question (voice input) - includes wake word detection
            question, detected_persona = listen_for_question([persona])
            
            # Update persona if wake word detected a different one
            if detected_persona != persona and detected_persona in PERSONAS:
                persona = detected_persona
                persona_name = PERSONAS[persona]['name']
                print(f"✅ Switched to {persona_name}\n")
            
            # Check if question is empty or only contains wake word (natural acknowledgment needed)
            question_lower = question.lower().strip() if question else ""
            
            # Wake words that might be in the question
            wake_word_map = {
                "tocqueville": ["hey alexis", "hey tocqueville", "alexis"],
                "weber": ["hey weber", "hey max", "weber"],
                "kant": ["hey immanuel", "hey kant", "immanuel"],
            }
            wake_words = wake_word_map.get(persona.lower(), ["hey alexis"])
            
            # Check if question is empty or only contains wake word
            is_only_wake_word = False
            if not question or len(question.strip()) == 0:
                is_only_wake_word = True
            else:
                # Check if question only contains wake word (with possible punctuation)
                question_clean = question_lower.strip(".,!?;: ")
                for wake_word in wake_words:
                    if question_clean == wake_word.lower() or question_clean == "":
                        is_only_wake_word = True
                        break
            
            if is_only_wake_word:
                # Casual acknowledgment when only wake word is detected
                persona_name = PERSONAS[persona]['name']
                acknowledgment_phrases = [
                    "Hey, what's up?",
                    "Hey there, what can I do for you?",
                    "Hey, what's going on?",
                    "Hey, how can I help?",
                    "Hey, what's on your mind?",
                ]
                import random
                acknowledgment = random.choice(acknowledgment_phrases)
                print(f"💬 {persona_name}: {acknowledgment}")
                
                # Speak the acknowledgment
                get_and_speak_response(acknowledgment, persona)
                
                # Enter active conversation mode - keep listening without wake word
                print(f"✅ {persona_name} is now active. Keep talking! (Say 'okay thanks' or 'okay bye' to exit)\n")
                
                # Active conversation loop - no wake word required
                while True:
                    try:
                        # Listen directly without wake word (active mode)
                        question, _ = listen_for_question([persona], require_wake_word=False)
                        question, _ = listen_for_question([persona], require_wake_word=False)
                        
                        if not question:
                            print("⚠️  No speech detected. Try again.\n")
                        
                        question_lower = question.lower().strip()
                        
                        # Check for goodbye phrases to exit active mode
                        goodbye_phrases = [
                            'okay thanks', 'ok thanks', 'okay thank you', 'ok thank you',
                            'okay bye', 'ok bye', 'okay goodbye', 'ok goodbye',
                            'thanks bye', 'thank you bye', 'thanks goodbye',
                            'that\'s all', 'that\'s it', 'all done', 'we\'re done'
                        ]
                        if any(phrase in question_lower for phrase in goodbye_phrases):
                            print(f"👋 {persona_name}: You're welcome! Goodbye!")
                            get_and_speak_response("You're welcome! Goodbye!", persona)
                            break  # Exit active mode, go back to wake word listening
                        
                        if 'switch' in question_lower or 'change avatar' in question_lower:
                            # Switch persona
                            persona = "weber" if persona == "tocqueville" else "tocqueville"
                            persona_name = PERSONAS[persona]['name']
                            print(f"✅ Switched to {persona_name}\n")
                            continue
                        
                        # Process the question
                        print(f"🎯 {persona_name} responding...")
                        get_and_speak_response(question, persona)
                        
                        # Small pause before next listening cycle
                        time.sleep(0.5)
                        
                    except KeyboardInterrupt:
                        print("\n👋 Goodbye!")
                        break
                    except Exception as e:
                        print(f"❌ Error: {e}")
                        import traceback
                        traceback.print_exc()
                        print("\nContinuing...")
                
                # After exiting active mode, continue outer loop (back to wake word listening)
                continue
            
            # If question was provided with wake word, process it directly
            # Check for "thank you" to close the agent
            question_lower = question.lower().strip()
            # Check for variations of "thank you"
            thank_you_phrases = ['thank you', 'thanks', 'thankyou', 'thank u', 'thanks a lot', 'thank you so much']
            if any(phrase in question_lower for phrase in thank_you_phrases):
                print("👋 You're welcome! Goodbye!")
                break
            
            if 'switch' in question_lower or 'change avatar' in question_lower:
                # Switch persona
                persona = "weber" if persona == "tocqueville" else "tocqueville"
                persona_name = PERSONAS[persona]['name']
                print(f"✅ Switched to {persona_name}\n")
                continue
            
            # Get answer and speak it directly (live conversation)
            get_and_speak_response(question, persona)
            
            # After responding, enter active conversation mode
            print(f"✅ {persona_name} is now active. Keep talking! (Say 'okay thanks' or 'okay bye' to exit)\n")
            
            # Active conversation loop - no wake word required
            while True:
                try:
                    # Listen directly without wake word (active mode)
                    question, _ = listen_for_question([persona], require_wake_word=False)
                    
                    if not question:
                        print("⚠️  No speech detected. Try again.\n")
                        continue
                    
                    question_lower = question.lower().strip()
                    
                    # Check for goodbye phrases to exit active mode
                    goodbye_phrases = [
                        'okay thanks', 'ok thanks', 'okay thank you', 'ok thank you',
                        'okay bye', 'ok bye', 'okay goodbye', 'ok goodbye',
                        'thanks bye', 'thank you bye', 'thanks goodbye',
                        'that\'s all', 'that\'s it', 'all done', 'we\'re done'
                    ]
                    if any(phrase in question_lower for phrase in goodbye_phrases):
                        print(f"👋 {persona_name}: You're welcome! Goodbye!")
                        get_and_speak_response("You're welcome! Goodbye!", persona)
                        break  # Exit active mode, go back to wake word listening
                    
                    if 'switch' in question_lower or 'change avatar' in question_lower:
                        # Switch persona
                        persona = "weber" if persona == "tocqueville" else "tocqueville"
                        persona_name = PERSONAS[persona]['name']
                        print(f"✅ Switched to {persona_name}\n")
                        continue
                    
                    # Process the question
                    print(f"🎯 {persona_name} responding...")
            get_and_speak_response(question, persona)
            
            # Small pause before next listening cycle
            time.sleep(0.5)
            
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
            print("\nContinuing...")
            
            # After exiting active mode, continue outer loop (back to wake word listening)
            continue


def multi_avatar_voice_loop(avatar_windows):
    """
    Shared voice loop for multiple avatars.
    Listens for wake words and routes questions to the correct avatar.
    
    Args:
        avatar_windows: List of dicts with 'window', 'persona_key', and 'signals' keys
    """
    global _selected_voice_id
    
    # Initialize vector DB for faster retrieval
    from src.rag.retriever import initialize_vector_db
    initialize_vector_db()
    
    # Wait a moment for avatar windows to fully initialize
    time.sleep(1)
    
    # Use Reed as default American male voice
    from src.tts.synthesizer import get_american_male_voices
    voices = get_american_male_voices()
    
    # Find Reed voice
    selected_voice_id = None
    for voice in voices:
        if 'reed' in voice['name'].lower():
            selected_voice_id = voice['id']
            break
    
    # Fallback to first available if Reed not found
    if not selected_voice_id and voices:
        selected_voice_id = voices[0]['id']
    
    _selected_voice_id = selected_voice_id
    
    if selected_voice_id:
        print(f"✅ Using voice: Reed (American male voice)")
    
    # Print avatar info
    print(f"\n🎭 {len(avatar_windows)} avatars active:")
    for av in avatar_windows:
        persona_name = PERSONAS[av['persona_key']]['name']
        print(f"   - {persona_name} (wake word: 'Hey {persona_name.split()[-1]}')")
    
    print(f"\n💬 Multiple avatars are listening...")
    print("   - Say a wake word to activate that avatar")
    print("   - Only the avatar whose wake word you say will respond")
    print("   - Press Ctrl+C to exit\n")
    print("=" * 70)
    
    while True:
        try:
            # Listen for wake word from any avatar
            # We'll detect which persona's wake word was said
            all_persona_keys = [av['persona_key'] for av in avatar_windows]
            
            # Listen for wake word from any of the active personas
            question, detected_persona = listen_for_question(all_persona_keys)
            
            # Find the avatar window for the detected persona
            target_avatar = None
            for av in avatar_windows:
                if av['persona_key'] == detected_persona:
                    target_avatar = av
                    break
            
            if not target_avatar:
                print(f"⚠️  Avatar for {detected_persona} not found. Try again.\n")
                continue
            
            # Check if question is empty or only contains wake word (natural acknowledgment needed)
            question_lower = question.lower().strip() if question else ""
            
            # Wake words that might be in the question
            wake_word_map = {
                "tocqueville": ["hey alexis", "hey tocqueville", "alexis"],
                "weber": ["hey weber", "hey max", "weber"],
                "kant": ["hey immanuel", "hey kant", "immanuel"],
            }
            wake_words = wake_word_map.get(detected_persona.lower(), ["hey alexis"])
            
            # Check if question is empty or only contains wake word
            is_only_wake_word = False
            if not question or len(question.strip()) == 0:
                is_only_wake_word = True
            else:
                # Check if question only contains wake word (with possible punctuation)
                question_clean = question_lower.strip(".,!?;: ")
                for wake_word in wake_words:
                    if question_clean == wake_word.lower() or question_clean == "":
                        is_only_wake_word = True
                        break
            
            if is_only_wake_word:
                # Casual acknowledgment when only wake word is detected
                persona_name = PERSONAS[detected_persona]['name']
                acknowledgment_phrases = [
                    "Hey, what's up?",
                    "Hey there, what can I do for you?",
                    "Hey, what's going on?",
                    "Hey, how can I help?",
                    "Hey, what's on your mind?",
                ]
                import random
                acknowledgment = random.choice(acknowledgment_phrases)
                print(f"💬 {persona_name}: {acknowledgment}")
                
                # Speak the acknowledgment
                get_and_speak_response(acknowledgment, detected_persona, avatar_window=target_avatar['window'])
                
                # Enter active conversation mode - keep listening without wake word
                print(f"✅ {persona_name} is now active. Keep talking! (Say 'okay thanks' or 'okay bye' to exit)\n")
                
                # Active conversation loop - no wake word required
                while True:
                    try:
                        # Listen directly without wake word (active mode)
                        question, _ = listen_for_question([detected_persona], require_wake_word=False)
                        
                        if not question:
                            print("⚠️  No speech detected. Try again.\n")
                            continue
                        
                        question_lower = question.lower().strip()
                        
                        # Check for goodbye phrases to exit active mode
                        goodbye_phrases = [
                            'okay thanks', 'ok thanks', 'okay thank you', 'ok thank you',
                            'okay bye', 'ok bye', 'okay goodbye', 'ok goodbye',
                            'thanks bye', 'thank you bye', 'thanks goodbye',
                            'that\'s all', 'that\'s it', 'all done', 'we\'re done'
                        ]
                        if any(phrase in question_lower for phrase in goodbye_phrases):
                            print(f"👋 {persona_name}: You're welcome! Goodbye!")
                            get_and_speak_response("You're welcome! Goodbye!", detected_persona, avatar_window=target_avatar['window'])
                            break  # Exit active mode, go back to wake word listening
                        
                        # Process the question
                        persona_name = PERSONAS[detected_persona]['name']
                        print(f"🎯 {persona_name} responding...")
                        
                        get_and_speak_response(question, detected_persona, avatar_window=target_avatar['window'])
                        
                        # Small pause before next listening cycle
                        time.sleep(0.5)
                        
                    except KeyboardInterrupt:
                        print("\n👋 Goodbye!")
                        break
                    except Exception as e:
                        print(f"❌ Error: {e}")
                        import traceback
                        traceback.print_exc()
                        print("\nContinuing...")
                
                # After exiting active mode, continue outer loop (back to wake word listening)
                continue
            
            # If question was provided with wake word, process it directly
            # Check for "thank you" to close the agent
            question_lower = question.lower().strip()
            # Check for variations of "thank you"
            thank_you_phrases = ['thank you', 'thanks', 'thankyou', 'thank u', 'thanks a lot', 'thank you so much']
            if any(phrase in question_lower for phrase in thank_you_phrases):
                print("👋 You're welcome! Goodbye!")
                break
            
            # Get answer and speak it using the target avatar's window
            persona_name = PERSONAS[detected_persona]['name']
            print(f"🎯 Routing to {persona_name}")
            
            get_and_speak_response(question, detected_persona, avatar_window=target_avatar['window'])
            
            # After responding, enter active conversation mode
            print(f"✅ {persona_name} is now active. Keep talking! (Say 'okay thanks' or 'okay bye' to exit)\n")
            
            # Active conversation loop - no wake word required
            while True:
                try:
                    # Listen directly without wake word (active mode)
                    question, _ = listen_for_question([detected_persona], require_wake_word=False)
                    
                    if not question:
                        print("⚠️  No speech detected. Try again.\n")
                        continue
                    
                    question_lower = question.lower().strip()
                    
                    # Check for goodbye phrases to exit active mode
                    goodbye_phrases = [
                        'okay thanks', 'ok thanks', 'okay thank you', 'ok thank you',
                        'okay bye', 'ok bye', 'okay goodbye', 'ok goodbye',
                        'thanks bye', 'thank you bye', 'thanks goodbye',
                        'that\'s all', 'that\'s it', 'all done', 'we\'re done'
                    ]
                    if any(phrase in question_lower for phrase in goodbye_phrases):
                        print(f"👋 {persona_name}: You're welcome! Goodbye!")
                        get_and_speak_response("You're welcome! Goodbye!", detected_persona, avatar_window=target_avatar['window'])
                        break  # Exit active mode, go back to wake word listening
                    
                    # Process the question
                    print(f"🎯 {persona_name} responding...")
                    get_and_speak_response(question, detected_persona, avatar_window=target_avatar['window'])
                    
                    # Small pause before next listening cycle
                    time.sleep(0.5)
                    
                except KeyboardInterrupt:
                    print("\n👋 Goodbye!")
                    break
                except Exception as e:
                    print(f"❌ Error: {e}")
                    import traceback
                    traceback.print_exc()
                    print("\nContinuing...")
            
            # After exiting active mode, continue outer loop (back to wake word listening)
            continue
            
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
            print("\nContinuing...")


def check_ollama_running() -> bool:
    """Check if Ollama is running."""
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=2)
        return response.status_code == 200
    except:
        return False


def main():
    """Main entry point - runs avatar(s) on main thread (required for macOS)."""
    print("=" * 70)
    print("🎭 Philosophy Avatar Voice Assistant")
    print("=" * 70)
    print("MULTI-AVATAR MODE - Multiple avatars listening simultaneously")
    print("=" * 70)
    
    # Pre-initialize vector DB early for faster responses
    print("\n🚀 Pre-initializing components for fast responses...")
    from src.rag.retriever import initialize_vector_db
    initialize_vector_db()
    
    # Check if Ollama is running
    if not check_ollama_running():
        print("❌ Ollama is NOT running!")
        print("   Start it with: ollama serve")
        print("   Or use: ./run.sh voice (which starts Ollama automatically)")
        return
    
    print("✅ Ollama is running")
    
    # Check if server is running
    try:
        response = requests.get("http://localhost:8000/", timeout=2)
        print("✅ Server is running")
    except:
        print("❌ Server is NOT running! Start it with: uvicorn src.server.main:app --reload")
        return
    
    if AVATAR_AVAILABLE:
        # Run multiple avatars on main thread
        from src.avatar_window import run_with_multiple_avatars
        
        # Configure which avatars to run
        avatar_configs = [
            {
                "persona_key": "tocqueville",
                "frames_folder": "avatar/frames/tocqueville",
                "fps": 10,
                "window_position": (100, 100)  # Left window
            },
            {
                "persona_key": "kant",
                "frames_folder": "avatar/frames/kant",
                "fps": 10,
                "window_position": (450, 100)  # Right window (350px spacing)
            }
        ]
        
        print("🎭 Starting multiple avatar windows on main thread...")
        run_with_multiple_avatars(avatar_configs, multi_avatar_voice_loop)
    else:
        # No avatar, run voice loop directly
        print("⚠️  Avatar window disabled (install PyQt5 to enable)")
        # Fallback: run single avatar voice loop
        voice_loop()


if __name__ == "__main__":
    main()



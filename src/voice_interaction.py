"""Voice-activated interaction with the avatar - listens and responds with audio."""

import requests
import sys
import os
import time
import tempfile
import warnings
import numpy as np
from typing import Tuple, Optional
from pathlib import Path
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
    except ImportError as exc:
        raise RuntimeError(
            "Voice recording requires sounddevice and soundfile. "
            "Run the project setup script to install desktop dependencies."
        ) from exc
    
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


def record_audio_continuous(silence_duration: float = 0.85, chunk_duration: float = 0.1, initial_chunk: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    """
    Record audio continuously until silence is detected (like Siri/Gemini Live).
    No hard time limit - keeps listening while you speak; stops when you go quiet.
    Uses Silero VAD for accurate voice activity detection.
    
    Args:
        silence_duration: Seconds of silence before stopping (0.85s = don't cut off on brief pauses)
        chunk_duration: Duration of each audio chunk to analyze (seconds) - shorter = faster detection (0.1s = very responsive)
        initial_chunk: Optional initial audio chunk to include (e.g., from wake word detection)
        
    Returns:
        Audio data as numpy array (float32, 16kHz mono), or None if no speech detected
    """
    try:
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError(
            "Continuous recording requires sounddevice. "
            "Run the project setup script to install desktop dependencies."
        ) from exc
    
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
            print(f"⚠️  VAD initialization error: {e}")
    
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
                    # Silero VAD expects torch Tensor, not numpy array
                    chunk_flat = chunk.flatten()
                    _log_audio_stats("vad_chunk", chunk_flat, sample_rate)
                    # Convert numpy array to torch tensor if needed
                    try:
                        import torch
                        if isinstance(chunk_flat, np.ndarray):
                            chunk_tensor = torch.from_numpy(chunk_flat).float()
                        else:
                            chunk_tensor = chunk_flat
                        # Silero VAD works on chunks, returns probability
                        speech_prob = vad_model(chunk_tensor, sample_rate)
                        # Extract scalar if it's a tensor
                        if hasattr(speech_prob, 'item'):
                            speech_prob = speech_prob.item()
                        is_speaking = speech_prob >= settings.vad_threshold
                    except ImportError:
                        # torch not available, fall back to energy-based
                        raise ImportError("torch not available for Silero VAD")
                except Exception as e:
                    # Silently fall back to energy-based VAD (don't spam logs)
                    is_speaking = detect_voice_activity(
                        chunk.flatten(), 
                        adaptive_threshold=adaptive_threshold,
                        recent_speech_energy=recent_speech_energy
                    )
            else:
                # Energy-based fallback
                chunk_flat = chunk.flatten()
                _log_audio_stats("vad_chunk", chunk_flat, sample_rate)
                is_speaking = detect_voice_activity(
                    chunk_flat,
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

    # Normalize if needed (protect against int16-style range)
    max_abs = np.max(np.abs(audio_data)) if audio_data.size else 0.0
    if max_abs > 1.0:
        if max_abs > 1.5:
            audio_data = audio_data / 32768.0
        else:
            audio_data = audio_data / max_abs

    # Return audio data directly (no temp file)
    return audio_data


def detect_attention_seeking_sound(audio_chunk: np.ndarray, recent_energy_history: list = None) -> bool:
    """
    Detects if audio sounds like someone trying to get attention.
    Humans respond to attention-seeking sounds, not perfect transcription.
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


def _log_audio_stats(name: str, audio: np.ndarray, sample_rate: int):
    """Debug helper: log basic audio stats."""
    # Only log when debug is enabled
    try:
        if not (settings.debug or settings.audio_debug):
            return
    except Exception:
        pass
    if audio is None:
        print(f"🔎 {name}: audio is None")
        return
    finite_mask = np.isfinite(audio)
    rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    print(
        f"🔎 {name}: sr={sample_rate}, dtype={audio.dtype}, shape={audio.shape}, "
        f"len_s={audio.size / sample_rate if sample_rate else 0:.3f}, "
        f"min={float(np.min(audio)) if audio.size else 0:.4f}, "
        f"max={float(np.max(audio)) if audio.size else 0:.4f}, "
        f"rms={rms:.4f}, finite={finite_mask.all()}, nans={np.isnan(audio).any()}, infs={np.isinf(audio).any()}"
    )


def _validate_and_prepare_audio(
    audio: np.ndarray,
    sample_rate: int,
    target_sr: int = 16000,
    context: str = "wake"
) -> Tuple[Optional[np.ndarray], int]:
    """
    Validate and normalize audio before transcription.
    Ensures: mono, float32, finite, scaled to [-1, 1], resampled to target_sr.
    """
    if audio is None or audio.size == 0:
        print(f"⚠️  {context}: empty audio buffer, skipping transcription")
        return None, sample_rate

    # Remove leading/trailing silence check? keep simple
    # Ensure float32
    if not np.issubdtype(audio.dtype, np.floating):
        audio = audio.astype(np.float32)
    else:
        audio = audio.astype(np.float32, copy=False)

    # Ensure mono
    if audio.ndim > 1:
        audio = np.mean(audio, axis=1)

    # Handle int16-style scaling if values look like int range
    if audio.size and np.max(np.abs(audio)) > 1.5:  # likely int16
        audio = audio / 32768.0

    # Replace NaN/Inf
    if not np.isfinite(audio).all():
        print(f"⚠️  {context}: found NaN/Inf, replacing with zeros")
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)

    # Scale/clamp
    max_abs = np.max(np.abs(audio)) if audio.size else 0.0
    if max_abs > 1.0:
        audio = np.clip(audio, -1.0, 1.0)


    # Resample if needed (simple linear resample to avoid introducing NaNs)
    if sample_rate != target_sr and sample_rate > 0:
        try:
            import numpy as _np
            orig_len = audio.shape[0]
            target_len = int(orig_len * target_sr / sample_rate)
            if target_len <= 0:
                raise ValueError("target_len<=0")
            x_old = _np.linspace(0, 1, orig_len, endpoint=False)
            x_new = _np.linspace(0, 1, target_len, endpoint=False)
            audio = _np.interp(x_new, x_old, audio).astype(_np.float32)
            sample_rate = target_sr
        except Exception as e:
            print(f"⚠️  {context}: resample failed ({e}), keeping original sr={sample_rate}")

    if audio is None or audio.size == 0:
        print(f"⚠️  {context}: audio empty after validation")
        return None, sample_rate
    
    # Final validation: ensure no NaN/Inf and minimum RMS to prevent faster-whisper warnings
    if not np.isfinite(audio).all():
        print(f"⚠️  {context}: audio still contains NaN/Inf after cleaning")
        return None, sample_rate
    
    # Check RMS - if audio is too quiet, it can cause numerical issues in faster-whisper
    rms = np.sqrt(np.mean(audio ** 2)) if audio.size else 0.0
    if rms < 1e-6:  # Extremely quiet audio
        print(f"⚠️  {context}: audio too quiet (RMS={rms:.2e}), skipping to prevent numerical errors")
        return None, sample_rate
    
    # Ensure audio is not all zeros (can cause divide-by-zero in mel spectrogram)
    if np.allclose(audio, 0.0, atol=1e-8):
        print(f"⚠️  {context}: audio is all zeros, skipping")
        return None, sample_rate

    return audio.astype(np.float32, copy=False), sample_rate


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
            "fuzzy": ["immanuel", "emmanuel", "manuel", "manual", "kant"],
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
    # Extra fuzzy aliases for Alexis specifically
    all_fuzzy_names.update({
        "lexus": "tocqueville",
        "alexa": "tocqueville",
        "alex": "tocqueville",
        "alice": "tocqueville",
        "manual": "kant",
        "manuel": "kant",
    })
    
    # Get display wake words (first one from each active persona)
    # Handle nested wake_word_map structure
    display_wake_words = []
    for k in (active_persona_keys or list(wake_word_map.keys())):
        if k in wake_word_map:
            # Get first exact wake word from nested structure
            patterns = wake_word_map[k]
            if patterns.get("exact") and len(patterns["exact"]) > 0:
                display_wake_words.append(patterns["exact"][0])
            else:
                display_wake_words.append("hey")
        else:
            display_wake_words.append("hey")
    
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError(
            "Wake-word detection requires sounddevice and soundfile. "
            "Run the project setup script to install desktop dependencies."
        ) from exc
    
    sample_rate = 16000
    # Faster chunking but with minimum commit window handled below
    chunk_duration = 0.3
    chunk_samples = int(chunk_duration * sample_rate)
    max_chunks = int(max_wait_time / chunk_duration)
    
    # Buffer to handle wake words split across chunks
    audio_buffer = []
    buffer_max_chunks = 3  # Keep last 3 chunks in buffer
    phrase_chunks = []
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
        except ImportError as exc:
            raise RuntimeError(
                "Wake-word detection requires faster-whisper. "
                "Run the project setup script to install desktop dependencies."
            ) from exc
        
        print("📥 Loading faster-whisper model for wake word detection...")
        # Use base model for better accuracy (still fast enough for wake words)
        detect_wake_word._model = WhisperModel("base", device="cpu", compute_type="int8")
    
    model = detect_wake_word._model
    
    # IMPROVEMENT #2: Minimum listening commitment
    # Track when speech starts - commit to listening for minimum time
    speech_start_time = None
    min_listening_duration = 1.5  # slightly longer commit window after speech starts
    required_silence_after = 0.7  # need this silence to stop after commit window
    recent_energy_history = []  # For sound-based detection
    last_voice_time = None
    
    # IMPROVEMENT #4: Visual feedback callback (will be set by caller if needed)
    visual_feedback_callback = None
    
    # Listen in chunks and check for wake word
    with sd.InputStream(samplerate=sample_rate, channels=1, dtype='float32', blocksize=chunk_samples) as stream:
        for chunk_num in range(max_chunks):
            chunk, _ = stream.read(chunk_samples)
            chunk_flat = chunk.flatten()
            current_time = time.time()
            
            # VAD sanity log before any voice activity checks
            _log_audio_stats("wake_vad_chunk", chunk_flat, sample_rate)
            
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
                phrase_chunks = []
            
            # IMPROVEMENT #2: Don't stop listening just because of short pause
            # Continue listening if we're within minimum commitment period
            if speech_start_time is not None:
                elapsed = current_time - speech_start_time
                if elapsed < min_listening_duration:
                    is_attention_seeking = True
                # Track last voice time
                if detect_voice_activity(chunk_flat):
                    last_voice_time = current_time
                # Stop if enough silence after commit window
                if last_voice_time and elapsed >= min_listening_duration:
                    if (current_time - last_voice_time) >= required_silence_after:
                        is_attention_seeking = False  # allow break conditions below
            
            # Add to buffer (for handling split wake words)
            audio_buffer.append(chunk)
            if len(audio_buffer) > buffer_max_chunks:
                audio_buffer.pop(0)
            if speech_start_time is not None:
                phrase_chunks.append(chunk)
            
            # If we detected "hey" in previous chunk, add this chunk to the "hey" buffer
            if potential_hey_detected:
                hey_chunk_buffer.append(chunk)
                if len(hey_chunk_buffer) > 2:  # Check up to 2 chunks after "hey"
                    hey_chunk_buffer.pop(0)
            
            # IMPROVEMENT #1: Only transcribe if sound-based detection suggests attention-seeking
            # OR if we're in minimum commitment period
            should_transcribe = is_attention_seeking or (speech_start_time is not None and 
                                                         (current_time - speech_start_time) < min_listening_duration)
            
            # Decide if we have enough audio to try transcription
            if should_transcribe and speech_start_time is not None:
                elapsed = current_time - speech_start_time
                silence_after = (current_time - last_voice_time) if last_voice_time else None
                ready_to_transcribe = False
                if elapsed >= min_listening_duration:
                    if silence_after is not None and silence_after >= required_silence_after:
                        ready_to_transcribe = True
                    elif elapsed >= (min_listening_duration + 0.3):
                        ready_to_transcribe = True

                if ready_to_transcribe:
                    # Build phrase from the full attention segment
                    if len(phrase_chunks) == 0:
                        continue
                    combined_audio = np.concatenate(phrase_chunks, axis=0)
                    min_samples = int(min_listening_duration * sample_rate)
                    if combined_audio.shape[0] < min_samples:
                        speech_start_time = None
                        last_voice_time = None
                        phrase_chunks = []
                        potential_hey_detected = False
                        hey_chunk_buffer = []
                        continue
                    text = ""

                if not ready_to_transcribe:
                    continue

                try:
                    # Validate/clean audio before transcription
                    audio_flat, validated_sr = _validate_and_prepare_audio(
                        combined_audio.flatten(),
                        sample_rate,
                        target_sr=16000,
                        context="wake"
                    )
                    if audio_flat is None:
                        # Reset phrase to avoid repeated tiny transcriptions
                        speech_start_time = None
                        last_voice_time = None
                        phrase_chunks = []
                        potential_hey_detected = False
                        hey_chunk_buffer = []
                        continue
                    _log_audio_stats("wake_chunk", audio_flat, validated_sr)
                    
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
                    
                    # Reset phrase buffers after transcription attempt
                    speech_start_time = None
                    last_voice_time = None
                    phrase_chunks = []
                    potential_hey_detected = False
                    hey_chunk_buffer = []
                    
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

                    # Fast-path: explicit wake phrases should trigger immediately.
                    # This avoids missing "hey alexis ..." while longer ambient speech is being processed.
                    import re
                    normalized_text = re.sub(r"[^\w\s]", " ", text_lower)
                    normalized_text = " ".join(normalized_text.split())
                    explicit_patterns = {
                        "tocqueville": [
                            r"\b(?:hey|hi|hello)\s+(?:alexis|alex|alexes|alexus|tocqueville|toc)\b",
                        ],
                        "kant": [
                            r"\b(?:hey|hi|hello)\s+(?:immanuel|emmanuel|emanuel|manuel|manual|kant)\b",
                        ],
                        "weber": [
                            r"\b(?:hey|hi|hello)\s+(?:weber|max|webber)\b",
                        ],
                    }
                    for persona_key, patterns in explicit_patterns.items():
                        if active_persona_keys and persona_key not in active_persona_keys:
                            continue
                        if any(re.search(pat, normalized_text) for pat in patterns):
                            if visual_feedback_callback:
                                try:
                                    visual_feedback_callback(persona_key)
                                except Exception:
                                    pass
                            print(f"\n✅ Wake word detected (explicit phrase) → {persona_key}")
                            return_chunk = combined_audio if combined_audio is not None else chunk
                            return True, persona_key, return_chunk
                    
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
                        
                        # Reject very short tokens so "i" / "I" don't match "immanuel"
                        if len(transcribed_clean) < 4:
                            return False
                        
                        if transcribed_clean == target_clean:
                            return True
                        
                        # Handle common transcription errors
                        name_variations = {
                            "alexis": ["alexes", "alexus", "alexi", "a lxs", "a-l-x's", "alex"],
                            "immanuel": ["immanuel", "emmanuel", "emanuel", "immanuell", "emanuell", "manuel", "manual"],
                            "kant": ["kant", "cant", "kantt"],
                            "weber": ["weber", "webber"],
                            "tocqueville": ["tocqueville", "tocquevill", "tocquevile"],
                        }
                        
                        if target_name in name_variations:
                            if transcribed_clean in name_variations[target_name]:
                                return True
                            # Check if transcribed name starts with target (handles "alexes" -> "alexis")
                            # Only when transcribed is long enough (already enforced len >= 4 above)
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
                                                except Exception:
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
                                            except Exception:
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
                                        except Exception:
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
                                        except Exception:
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
                    print(f"⚠️  Transcription error: {e}")
                    speech_start_time = None
                    last_voice_time = None
                    phrase_chunks = []
                    potential_hey_detected = False
                    hey_chunk_buffer = []
                    continue
            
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
    except ImportError as exc:
        raise RuntimeError(
            "Transcription requires faster-whisper. "
            "Run the project setup script to install desktop dependencies."
        ) from exc
    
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
    
    # Validate/prepare audio
    audio_data, sample_rate = _validate_and_prepare_audio(audio_data, sample_rate, target_sr=16000, context="transcribe")
    if audio_data is None:
        raise RuntimeError("Invalid audio data for transcription")
    _log_audio_stats("transcribe_input", audio_data, sample_rate)
    
    # Transcribe using faster-whisper or openai-whisper
    try:
        import warnings
        # Suppress mel spectrogram warnings from faster-whisper on silence/low-volume chunks
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*divide by zero.*", category=RuntimeWarning)
            warnings.filterwarnings("ignore", message=".*overflow.*", category=RuntimeWarning)
            warnings.filterwarnings("ignore", message=".*invalid value.*", category=RuntimeWarning)
            # Check if it's faster-whisper (WhisperModel) or openai-whisper
            # faster-whisper's WhisperModel.transcribe() returns (segments, info) tuple
            # openai-whisper's transcribe() returns a dict
            try:
                # Try faster-whisper API first (returns tuple)
                segments, info = model.transcribe(audio_data, beam_size=5, language="en", vad_filter=False)
                text_parts = []
                for segment in segments:
                    text_parts.append(segment.text)
                text = " ".join(text_parts).strip()
            except (TypeError, ValueError):
                # If that fails, try openai-whisper API (returns dict)
                result = model.transcribe(audio_data, language="en")
                if isinstance(result, dict):
                    text = result["text"].strip()
                else:
                    raise RuntimeError(f"Unexpected transcription result type: {type(result)}")
    except Exception as e:
        raise RuntimeError(f"Transcription failed: {e}")
    
    return text


def listen_for_question(
    active_persona_keys: list = None,
    require_wake_word: bool = True,
    avatar_window=None,
    avatar_windows: list = None,
) -> Tuple[str, str]:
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
    
    listening_window = None

    def _start_listening_thinking(persona_key: str):
        nonlocal listening_window
        try:
            if avatar_window:
                avatar_window.start_thinking()
                listening_window = avatar_window
                return
            if avatar_windows:
                for av in avatar_windows:
                    if av.get("persona_key") == persona_key:
                        av["window"].start_thinking()
                        listening_window = av["window"]
                        return
            # Single-avatar fallback
            if AVATAR_AVAILABLE and active_persona_keys and len(active_persona_keys) == 1:
                avatar_start_thinking()
        except Exception:
            pass

    def _stop_listening_thinking():
        try:
            if listening_window:
                listening_window.stop_thinking()
            elif AVATAR_AVAILABLE and active_persona_keys and len(active_persona_keys) == 1:
                avatar_stop_thinking()
        except Exception:
            pass

    if require_wake_word:
        # Step 1: Wait for wake word (returns detected persona and audio chunk)
        print("👂 Listening for wake word...")
        detected, detected_persona, wake_word_chunk = detect_wake_word(active_persona_keys)
        if not detected:
            print("⚠️  Wake word not detected")
            return "", ""
        
        print(f"✅ Wake word detected for {detected_persona}")
        _start_listening_thinking(detected_persona)
        
        # Step 2: Record until you go quiet (longer silence = don't cut off mid-sentence)
        audio_data = record_audio_continuous(silence_duration=0.85, chunk_duration=0.1, initial_chunk=wake_word_chunk)
    else:
        # Active conversation mode: listen directly without wake word
        print("👂 Listening...")
        detected_persona = active_persona_keys[0] if active_persona_keys else "tocqueville"
        _start_listening_thinking(detected_persona)
        audio_data = record_audio_continuous(silence_duration=0.85, chunk_duration=0.1, initial_chunk=None)
    
    if audio_data is None:
        print("⚠️  No audio recorded")
        _stop_listening_thinking()
        return "", detected_persona
    
    # Step 3: Transcribe (using in-memory audio data, no temp files)
    print("🔄 Transcribing audio...")
    question = transcribe_audio(audio_data, sample_rate=16000)
    
    if question:
        print(f"📝 Raw transcription: '{question}'")
        # Remove wake word from the beginning if present (only if we required wake word)
        # Generic: strip leading "hey <any word>" so it works for any name (Alexis, Weber, etc.)
        if require_wake_word:
            import re
            question_lower = question.lower().strip()
            # Strip "hey <word>" or "hey <word>, " etc. at start (any name, not persona-specific)
            generic_wake = re.sub(r"^hey\s+\w+[\s,.:;!?-]*", "", question, count=1, flags=re.IGNORECASE).strip()
            if generic_wake != question:
                question = generic_wake
            # If nothing left or only a short attention word, treat as empty
            question_clean = question.lower().strip(".,!?;: ").strip()
            attention_only = {"hey", "hi", "hello"}
            if len(question_clean.split()) == 0 or question_clean in attention_only:
                question = ""
        
        if question:
            print(f"💬 You said: {question}")
        else:
            print("💬 You said: [wake word only]")
    else:
        print("⚠️  No speech detected. Try speaking louder or closer to the microphone.")
        _stop_listening_thinking()
    
    return question, detected_persona


# Global variable to store selected voice IDs per persona
_selected_voice_ids = {}


def _choose_voice_by_name(voices, preferred_names):
    """Pick a voice id by name preference (case-insensitive)."""
    if not voices:
        return None
    for pref in preferred_names:
        for voice in voices:
            if pref.lower() in voice["name"].lower():
                return voice["id"]
    return None


def _filter_us_voices(voices):
    """Return voices that are clearly US English (en-US) or US-specific names."""
    if not voices:
        return []
    us_voices = []
    for voice in voices:
        name = voice.get("name", "")
        vid = voice.get("id", "")
        name_lower = name.lower()
        id_lower = vid.lower()
        if "en-us" in id_lower or "english (us)" in name_lower or "english (u.s.)" in name_lower:
            us_voices.append(voice)
    return us_voices


def _voice_name_from_id(voices, voice_id: Optional[str]) -> str:
    """Resolve a voice id to a human-readable name."""
    if not voice_id or not voices:
        return "default"
    for voice in voices:
        if voice.get("id") == voice_id:
            return voice.get("name", "default")
    return "default"


def _get_voice_id_for_persona(persona_key: Optional[str]):
    """Get the preferred voice id for a persona (if configured)."""
    if not persona_key:
        return _selected_voice_ids.get("default")
    return _selected_voice_ids.get(persona_key) or _selected_voice_ids.get("default")


def _initialize_persona_voice_mapping():
    """Initialize persona -> voice mapping for active TTS provider."""
    global _selected_voice_ids

    tts_provider = (settings.tts_provider or "").lower()

    if tts_provider == "vapi":
        default_voice = (
            settings.vapi_voice_id_default
            or settings.vapi_voice_id
            or "alloy"
        )
        tocqueville_voice = settings.vapi_voice_id_tocqueville or default_voice
        kant_voice = settings.vapi_voice_id_kant or default_voice
        weber_voice = settings.vapi_voice_id_weber or default_voice

        _selected_voice_ids = {
            "tocqueville": tocqueville_voice,
            "kant": kant_voice,
            "weber": weber_voice,
            "default": default_voice,
        }
        print("✅ Vapi voice mapping:")
        print(f"   Tocqueville → {tocqueville_voice}")
        print(f"   Kant        → {kant_voice}")
        print(f"   Weber       → {weber_voice}")
        if len({tocqueville_voice, kant_voice, weber_voice}) < 3:
            print("⚠️  Some personas share the same Vapi voice. Set persona-specific VAPI_VOICE_ID_* vars for distinct voices.")
        return

    if tts_provider == "piper":
        default_voice = settings.piper_voice_default or settings.piper_voice
        tocqueville_voice = settings.piper_voice_tocqueville or default_voice
        kant_voice = settings.piper_voice_kant or default_voice
        weber_voice = settings.piper_voice_weber or default_voice
        _selected_voice_ids = {
            "tocqueville": tocqueville_voice,
            "kant": kant_voice,
            "weber": weber_voice,
            "default": default_voice,
        }
        print("✅ Piper voice mapping:")
        print(f"   Tocqueville → {tocqueville_voice}")
        print(f"   Kant        → {kant_voice}")
        print(f"   Weber       → {weber_voice}")
        if len({tocqueville_voice, kant_voice, weber_voice}) < 3:
            print("⚠️  Some personas share the same Piper voice. Set PIPER_VOICE_* vars for distinct voices.")
        return

    # Local pyttsx3 voice selection path
    from src.tts.synthesizer import get_american_male_voices
    voices = get_american_male_voices()
    us_voices = _filter_us_voices(voices)
    tocqueville_voice = _choose_voice_by_name(us_voices, ["Aman", "Reed (English (US))", "Rocko (English (US))", "Eddy (English (US))"])
    kant_voice = _choose_voice_by_name(us_voices, ["Rocko (English (US))", "Reed (English (US))", "Eddy (English (US))", "Aman"])
    weber_voice = _choose_voice_by_name(us_voices, ["Eddy (English (US))", "Reed (English (US))", "Rocko (English (US))", "Aman"])
    default_voice = tocqueville_voice or (us_voices[0]["id"] if us_voices else (voices[0]["id"] if voices else None))

    _selected_voice_ids = {
        "tocqueville": tocqueville_voice or default_voice,
        "kant": kant_voice or default_voice,
        "weber": weber_voice or default_voice,
        "default": default_voice,
    }

    if default_voice:
        print("✅ Voice mapping:")
        print(f"   Tocqueville → {_voice_name_from_id(voices, tocqueville_voice)}")
        print(f"   Kant        → {_voice_name_from_id(voices, kant_voice)}")
        print(f"   Weber       → {_voice_name_from_id(voices, weber_voice)}")
        if not tocqueville_voice or not kant_voice or not weber_voice:
            print("⚠️  Limited US voices found; some personas may share the same voice.")

# Conversation log location (notes)
_CONVERSATION_LOG_PATH = Path("notes/conversation_log.txt")


def _append_conversation_log(persona_name: str, question: str, answer: str):
    """Append a Q/A pair to notes for later reference."""
    if not question or not answer:
        return
    try:
        _CONVERSATION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = (
            f"[{timestamp}] {persona_name}\n"
            f"Q: {question.strip()}\n"
            f"A: {answer.strip()}\n"
            f"{'-' * 60}\n"
        )
        _CONVERSATION_LOG_PATH.open("a", encoding="utf-8").write(entry)
    except Exception as e:
        print(f"⚠️  Could not write conversation log: {e}")


# Debate transcripts (separate from single-avatar Q&A in conversation_log.txt)
_DEBATE_LOG_PATH = Path("notes/debate_log.txt")


def _debate_log_session_start(topic: str, persona_keys: list) -> None:
    """Write header for a new debate session."""
    try:
        _DEBATE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        names = ", ".join(PERSONAS[p]["name"] for p in persona_keys if p in PERSONAS)
        header = (
            f"\n{'=' * 60}\n"
            f"[DEBATE {ts}]\n"
            f"Topic: {topic.strip()}\n"
            f"Participants: {names}\n"
            f"{'-' * 60}\n"
        )
        _DEBATE_LOG_PATH.open("a", encoding="utf-8").write(header)
    except Exception as e:
        print(f"⚠️  Could not write debate log (header): {e}")


def _debate_log_turn(speaker: str, text: str) -> None:
    """Append one speaker turn to the debate log."""
    if not text or not str(text).strip():
        return
    try:
        _DEBATE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = f"{speaker}: {str(text).strip()}\n"
        _DEBATE_LOG_PATH.open("a", encoding="utf-8").write(entry)
    except Exception as e:
        print(f"⚠️  Could not write debate log (turn): {e}")


def _debate_log_session_end(reason: str = "completed") -> None:
    """Write footer line after a debate session."""
    try:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"{'-' * 60}\n[Session end {ts}] {reason}\n"
        _DEBATE_LOG_PATH.open("a", encoding="utf-8").write(line)
    except Exception as e:
        print(f"⚠️  Could not write debate log (footer): {e}")


# Phrases that should end active conversation and return to wake word listening.
GOODBYE_PHRASES = [
    "thank you", "thanks", "thankyou", "thanks a lot", "thanks so much",
    "okay thanks", "ok thanks", "okay thank you", "ok thank you",
    "thanks bye", "thank you bye", "thanks goodbye", "thank you goodbye",
    "alright thanks", "alright thank you", "cool thanks", "great thanks",
    "appreciate it", "much appreciated", "appreciate that",
    "okay bye", "ok bye", "bye", "goodbye", "see you", "see ya", "catch you later",
    "talk to you later", "talk later", "later",
    "that's all", "thats all", "that's it", "thats it", "all done", "we're done"
]

def is_goodbye_phrase(text: str) -> bool:
    if not text:
        return False
    import re
    lowered = text.lower().strip()
    # Normalize: remove punctuation, collapse spaces (handles "okay, thank you" vs "okay thank you")
    normalized = re.sub(r"[^\w\s]", " ", lowered)
    normalized = " ".join(normalized.split())
    # Substring match on both raw and normalized (covers transcription quirks)
    if any(phrase in lowered for phrase in GOODBYE_PHRASES):
        return True
    if any(phrase in normalized for phrase in GOODBYE_PHRASES):
        return True
    # Short phrase that is only thanks/bye (e.g. "okay thank you" with odd transcription)
    words = normalized.split()
    if len(words) <= 5 and ("thank" in normalized or "thanks" in normalized or "bye" in normalized):
        return True
    return False


def is_wake_or_greeting_only(text: str, persona_key: str) -> bool:
    """
    True when the utterance is only wake/greeting noise, e.g.:
    - "hey alexis"
    - "hey alexis hey"
    - "hello immanuel"
    This prevents long LLM answers to non-questions.
    """
    if not text:
        return True
    import re
    normalized = re.sub(r"[^\w\s]", " ", text.lower())
    tokens = [t for t in normalized.split() if t]
    if not tokens:
        return True

    generic = {"hey", "hi", "hello", "yo", "ok", "okay", "there"}
    persona_aliases = {
        "tocqueville": {"alexis", "alex", "alexes", "alexus", "tocqueville", "toc"},
        "kant": {"immanuel", "emmanuel", "emanuel", "manuel", "manual", "kant"},
        "weber": {"weber", "webber", "max"},
    }
    allowed = set(generic)
    allowed.update(persona_aliases.get((persona_key or "").lower(), set()))

    # If all words are greetings/name aliases, treat as wake-only.
    if all(tok in allowed for tok in tokens):
        return True

    # Short utterances that are mostly greetings should still be treated as wake-only.
    if len(tokens) <= 6:
        allowed_count = sum(1 for tok in tokens if tok in allowed)
        if allowed_count >= max(1, len(tokens) - 1):
            return True

    return False


def _allow_structural_refs(user_text: str) -> bool:
    """Allow chapter/volume/page mentions only when user explicitly asks for references."""
    if not user_text:
        return False
    lowered = user_text.lower()
    trigger_phrases = [
        "chapter", "volume", "book ", "section", "part ", "page", "pages",
        "cite", "citation", "reference", "where exactly", "which chapter",
        "which volume", "source", "line number", "line numbers",
    ]
    return any(p in lowered for p in trigger_phrases)


def _strip_structural_refs(text: str) -> str:
    """Remove chapter/volume/book/page style references from spoken output."""
    if not text:
        return ""
    import re
    cleaned = text
    # Parenthetical structural references, e.g. "(Book II, Chapter 3)"
    cleaned = re.sub(
        r"\((?:[^)]*\b(?:book|volume|vol\.?|chapter|ch\.?|section|sec\.?|part|page|pp\.)\b[^)]*)\)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Inline structural references, e.g. "in chapter 3", "Book II", "Vol. 1", "page 42"
    cleaned = re.sub(
        r"\b(?:in|from|see|as discussed in|according to)?\s*"
        r"(?:book|volume|vol\.?|chapter|ch\.?|section|sec\.?|part|page|pp\.)\s*"
        r"[ivxlcdm\d]+(?:\s*(?:,|and|to|-)\s*[ivxlcdm\d]+)*\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Cleanup punctuation/spacing artifacts
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([,.;:]){2,}", r"\1", cleaned)
    return cleaned.strip()


def _is_negative_resume(text: str) -> bool:
    """True when user says 'no' / 'continue', meaning resume prior flow."""
    if not text:
        return False
    import re
    normalized = re.sub(r"[^\w\s]", " ", text.lower())
    normalized = " ".join(normalized.split())
    short = normalized.strip()
    negatives = {
        "no",
        "nope",
        "nah",
        "nothing",
        "nothing else",
        "its okay",
        "it's okay",
        "all good",
        "carry on",
        "continue",
        "go on",
        "never mind",
        "nevermind",
    }
    if short in negatives:
        return True
    return short.startswith("no ") or short.startswith("continue ") or short.startswith("go on ")


def is_end_debate_phrase(text: str) -> bool:
    """Detect explicit user intent to stop debate mode."""
    if not text:
        return False
    import re
    normalized = re.sub(r"[^\w\s]", " ", text.lower())
    normalized = " ".join(normalized.split())
    phrases = [
        "end debate",
        "stop debate",
        "finish debate",
        "close debate",
        "wrap up debate",
        "end the debate",
        "stop the debate",
        "finish the debate",
        "close the debate",
        "wrap up the debate",
        "lets end debate",
        "let us end debate",
    ]
    return any(p in normalized for p in phrases)


def _capture_interruption_followup(
    persona_key: str,
    avatar_window=None,
    avatar_windows: list = None,
) -> Optional[str]:
    """
    After an interrupt, ask for user interjection and capture it.
    Returns:
      - ""  => user said "no"/resume
      - text => user provided an interjection/question
      - None => no clear input captured
    """
    ask_line = "Sorry, you were saying something?"
    speak_direct(ask_line, avatar_window=avatar_window, persona_key=persona_key)
    user_text, _ = listen_for_question(
        [persona_key],
        require_wake_word=False,
        avatar_window=avatar_window,
        avatar_windows=avatar_windows,
    )
    user_text = (user_text or "").strip()
    if not user_text:
        return None
    if _is_negative_resume(user_text):
        return ""
    return user_text


# Short closing lines when user says thanks/bye (max ~10 words)
FAREWELL_PHRASES = [
    "It was good talking to you.",
    "Good talking to you.",
    "Talk to you later.",
    "Alright, talk soon.",
    "Sure, I'm here if you need me.",
    "Sounds good. Bye.",
    "Take care.",
]


def _clean_one_liner(text: str) -> str:
    """Normalize model output to a single short spoken line."""
    if not text:
        return ""
    cleaned = " ".join(text.strip().split())
    cleaned = cleaned.strip(' "\'')
    if "\n" in cleaned:
        cleaned = cleaned.split("\n", 1)[0].strip()
    if len(cleaned) > 180:
        cleaned = cleaned[:180].rstrip()
    return cleaned


def _generate_persona_opener(persona_key: str, mode: str, topic: str = "", question: str = "") -> str:
    """
    Generate dynamic opening lines from the persona style.
    mode: "question_ack" | "debate_intro"
    """
    try:
        from src.rag.prompts import get_persona_template
        from src.rag.llm_client import call_llm

        persona_prompt = get_persona_template(persona_key)
        if mode == "question_ack":
            user_prompt = (
                "Generate one short spoken acknowledgement line before answering a user's question. "
                "Requirements: natural, warm, human, single sentence, max 16 words, no markdown, no labels, no quotes. "
                f"Question: {question or 'User asked a thoughtful question.'}"
            )
        else:
            user_prompt = (
                "Generate one short humorous spoken opener for starting a debate. "
                "Requirements: light humor, single sentence, max 18 words, no markdown, no labels, no quotes. "
                f"Debate topic: {topic or 'general philosophy'}"
            )

        line = call_llm(
            system_prompt=persona_prompt,
            user_prompt=user_prompt,
            context="",
            temperature=0.9,
            max_tokens=48,
            stream=False,
        )
        line = _clean_one_liner(line)
        if line:
            return line
    except Exception:
        pass

    # Safety fallback only if dynamic generation fails.
    if mode == "question_ack":
        return "That is a great question."
    return f"All right, debate mode on: {topic or 'philosophy'}."


def _human_question_ack(persona_key: str, question: str = "") -> str:
    """Dynamic acknowledgement before answering a question."""
    return _generate_persona_opener(persona_key, mode="question_ack", question=question)


def _debate_humor_intro(topic: str, persona_key: str) -> str:
    """Dynamic humorous opener before starting debate mode."""
    return _generate_persona_opener(persona_key, mode="debate_intro", topic=topic)


def respond_humanlike(question: str, persona_key: str, avatar_window=None):
    """Answer normally without an extra pre-greeting line."""
    return get_and_speak_response(question, persona_key, avatar_window=avatar_window)


def start_debate_humanlike(topic: str, starter_persona_key: str, persona_keys: list, avatar_window=None, avatar_windows: list = None):
    """Kick off debate with a clear announcement, then optional humor, then debate loop."""
    topic_clean = (topic or "general philosophy").strip().rstrip(".?")
    announcement = f"Starting debate now. Topic: {topic_clean}."
    speak_direct(announcement, avatar_window=avatar_window, persona_key=starter_persona_key)
    speak_direct(
        _debate_humor_intro(topic, starter_persona_key),
        avatar_window=avatar_window,
        persona_key=starter_persona_key,
    )
    run_debate(topic, persona_keys, avatar_windows=avatar_windows, rounds=2)


def _clean_tts_chunk(text: str, allow_structural_refs: bool = False) -> str:
    """Remove leading punctuation/noise that sounds glitchy in TTS."""
    if not text:
        return ""
    import re
    cleaned = re.sub(r"^[\s\.,;:!?-]+", "", text).strip()
    if not allow_structural_refs:
        cleaned = _strip_structural_refs(cleaned)
    # Skip tiny fragments that often become audible clicks/noise.
    if len(cleaned) < 2:
        return ""
    return cleaned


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
    global _selected_voice_ids, _is_speaking  # Declare global at the start
    
    # Set speaking flag to prevent wake word detection during TTS
    _is_speaking = True
    
    # Enable interrupt-on-user-speech for single-avatar Q&A only (not debate)
    if avatar_window:
        avatar_window._allow_speaking_interrupt = True
        avatar_window._speaking_was_interrupted = False
    
    from src.tts.synthesizer import speak_text
    from src.rag.streaming_answerer import synthesize_answer_streaming
    
    persona_name = PERSONAS[persona_key]['name']
    persona = {"key": persona_key, "name": persona_name}
    allow_structural_refs = _allow_structural_refs(question)
    
    print(f"\n💬 {persona_name} is responding...")
    sys.stdout.flush()
    
    # Stream response and speak as we get it (like real conversation)
    was_interrupted = False
    try:
        # Start thinking animation during retrieval
        if avatar_window:
            avatar_window.start_thinking()
        elif AVATAR_AVAILABLE:
            avatar_start_thinking()
        full_answer = ""
        sentence_buffer = ""
        import re
        thinking_stopped = False
        
        # Start speaking as soon as we have a sentence
        for chunk in synthesize_answer_streaming(question, persona, mode="avatar"):
            # Hard-cancel: if user has already started speaking, stop generating more TTS
            if avatar_window and getattr(avatar_window, "_interrupt_speaking", False):
                avatar_window._speaking_was_interrupted = True
                was_interrupted = True
                break
            full_answer += chunk
            sentence_buffer += chunk
            if not thinking_stopped:
                if avatar_window:
                    avatar_window.stop_thinking()
                elif AVATAR_AVAILABLE:
                    avatar_stop_thinking()
                thinking_stopped = True
            
            # Speak on phrase boundaries (. ! ? ,) so we don't wait for full sentences
            # This reduces the pause between statements
            parts = re.split(r'(?<=[.!?,])\s+', sentence_buffer)
            if len(parts) >= 2:  # At least one complete phrase (ended by . ! ? or ,)
                complete_sentence = parts[0]
                complete_sentence = _clean_tts_chunk(
                    complete_sentence,
                    allow_structural_refs=allow_structural_refs,
                )
                if complete_sentence:
                    # Speak with animation (uses main-thread TTS on macOS)
                    if avatar_window:
                        # Use specific avatar window
                        avatar_window._speaking_complete.clear()
                        voice_id = _get_voice_id_for_persona(persona_key) or ""
                        avatar_window.signals.speak_text.emit(complete_sentence.strip(), voice_id)
                        avatar_window._speaking_complete.wait(timeout=60)
                        if getattr(avatar_window, "_speaking_was_interrupted", False):
                            was_interrupted = True
                            break
                    elif AVATAR_AVAILABLE:
                        voice_id = _get_voice_id_for_persona(persona_key) or ""
                        avatar_speak_text(complete_sentence.strip(), voice_id)
                    else:
                        try:
                            voice_id = _get_voice_id_for_persona(persona_key)
                            speak_text(complete_sentence.strip(), voice_gender="male", voice_id=voice_id, use_gtts=False)
                        except:
                            pass
                
                # Keep the incomplete part (rest of buffer after first phrase)
                sentence_buffer = "".join(parts[1:])
        
        # Speak any remaining text (skip if user interrupted)
        if getattr(avatar_window, "_speaking_was_interrupted", False) if avatar_window else False:
            was_interrupted = True
            print("\n⏹️  Interrupted by user.")
        else:
            sentence_buffer = _clean_tts_chunk(
                sentence_buffer,
                allow_structural_refs=allow_structural_refs,
            )
            if sentence_buffer:
                if avatar_window:
                    avatar_window._speaking_complete.clear()
                    voice_id = _get_voice_id_for_persona(persona_key) or ""
                    avatar_window.signals.speak_text.emit(sentence_buffer.strip(), voice_id)
                    avatar_window._speaking_complete.wait(timeout=60)
                elif AVATAR_AVAILABLE:
                    voice_id = _get_voice_id_for_persona(persona_key) or ""
                    avatar_speak_text(sentence_buffer.strip(), voice_id)
                else:
                    try:
                        voice_id = _get_voice_id_for_persona(persona_key)
                        speak_text(sentence_buffer.strip(), voice_gender="male", voice_id=voice_id, use_gtts=False)
                    except:
                        pass
        
        if not (avatar_window and getattr(avatar_window, "_speaking_was_interrupted", False)):
            print(f"\n✅ {persona_name} finished speaking.")
            _append_conversation_log(persona_name, question, full_answer)
        
    except Exception as e:
        _is_speaking = False
        # Make sure avatar stops on error
        if avatar_window:
            avatar_window.signals.stop_speaking.emit()
        elif AVATAR_AVAILABLE:
            avatar_stop_speaking()
        # Stop thinking animation on error
        if avatar_window:
            avatar_window.stop_thinking()
        elif AVATAR_AVAILABLE:
            avatar_stop_thinking()
        
        # Check if it's an Ollama connection error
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
        # Tell avatar to leave speaking state (no timer: caller signals when response is complete)
        if avatar_window:
            avatar_window._allow_speaking_interrupt = False
            avatar_window.signals.stop_speaking.emit()
        _is_speaking = False
    return was_interrupted


def speak_direct(text: str, avatar_window=None, persona_key: Optional[str] = None):
    """Speak a short acknowledgement without invoking the LLM."""
    if not text:
        return False
    was_interrupted = False
    try:
        if avatar_window:
            # Enable interrupt-on-speech for direct utterances as well (e.g. debate, acknowledgments).
            avatar_window._allow_speaking_interrupt = True
            avatar_window._speaking_was_interrupted = False
            avatar_window._speaking_complete.clear()
            voice_id = _get_voice_id_for_persona(persona_key) or ""
            avatar_window.signals.speak_text.emit(text, voice_id)
            # Long timeout for debate; break early if user interrupted.
            finished = avatar_window._speaking_complete.wait(timeout=120)
            interrupted_now = bool(getattr(avatar_window, "_speaking_was_interrupted", False))
            if interrupted_now:
                print("⏹️  Direct speech interrupted by user.")
                avatar_window.signals.stop_speaking.emit()
                was_interrupted = True
            elif finished:
                avatar_window.signals.stop_speaking.emit()
            else:
                print("⚠️  Speak direct timed out; not emitting stop to avoid cutting off avatar.")
            avatar_window._allow_speaking_interrupt = False
        elif AVATAR_AVAILABLE:
            voice_id = _get_voice_id_for_persona(persona_key) or ""
            avatar_speak_text(text, voice_id)
        else:
            from src.tts.synthesizer import speak_text
            voice_id = _get_voice_id_for_persona(persona_key)
            speak_text(text, voice_gender="male", voice_id=voice_id, use_gtts=False)
    except Exception as e:
        print(f"⚠️  Direct speak error: {e}")
    return was_interrupted


def _format_debate_history(history: list, max_items: int = 6) -> str:
    if not history:
        return "None."
    trimmed = history[-max_items:]
    lines = [f"- {h['persona_name']}: {h['text'].strip()}" for h in trimmed]
    return "\n".join(lines)


def _format_persona_history(history: list, persona_key: str, self_items: int = 3, other_items: int = 3) -> tuple[str, str]:
    """Return (self_history_block, other_history_block) for debate memory."""
    self_turns = [h for h in history if h.get("persona_key") == persona_key][-self_items:]
    other_turns = [h for h in history if h.get("persona_key") != persona_key][-other_items:]

    if self_turns:
        self_block = "\n".join([f"- {h['persona_name']}: {h['text'].strip()}" for h in self_turns])
    else:
        self_block = "None yet."

    if other_turns:
        other_block = "\n".join([f"- {h['persona_name']}: {h['text'].strip()}" for h in other_turns])
    else:
        other_block = "None yet."

    return self_block, other_block


def _responses_mean_agreement(topic: str, a_name: str, a_text: str, b_name: str, b_text: str) -> bool:
    """
    Judge whether two debate responses are substantively aligned.
    Returns True only for clear, explicit consensus.
    If there is any meaningful nuance/disagreement signal, return False.
    """
    def _contains_any(text: str, phrases: list[str]) -> bool:
        t = (text or "").lower()
        return any(p in t for p in phrases)

    # Be conservative: only early-stop when both turns explicitly signal agreement
    # and neither contains contrast/disagreement markers.
    agree_cues = [
        "i agree", "we agree", "i concur", "i share", "in agreement",
        "common ground", "shared view", "similarly", "likewise",
    ]
    contrast_cues = [
        "however", "but", "yet", "although", "though", "whereas",
        "on the other hand", "i disagree", "i differ", "i diverge",
        "not entirely", "partly", "to some extent", "tension", "nuance",
        "still", "nevertheless", "nonetheless", "in contrast",
    ]

    a_has_agree = _contains_any(a_text, agree_cues)
    b_has_agree = _contains_any(b_text, agree_cues)
    a_has_contrast = _contains_any(a_text, contrast_cues)
    b_has_contrast = _contains_any(b_text, contrast_cues)

    # No explicit agreement on both sides -> keep debating.
    if not (a_has_agree and b_has_agree):
        return False
    # Any nuance/disagreement marker -> keep debating.
    if a_has_contrast or b_has_contrast:
        return False

    try:
        from src.rag.llm_client import call_llm
        prompt = (
            "You are classifying debate alignment.\n"
            f"Topic: {topic}\n\n"
            f"{a_name}: {a_text}\n\n"
            f"{b_name}: {b_text}\n\n"
            "Do these two responses explicitly and fully agree on the core position with no substantive nuance or disagreement?\n"
            "Answer with exactly one token: YES or NO."
        )
        out = (call_llm(prompt, topic, context="", temperature=0.0, max_tokens=3, stream=False) or "").strip().upper()
        return out.startswith("YES")
    except Exception:
        # Conservative fallback: do not force early stop if judge fails.
        return False


def _generate_debate_conclusion(topic: str, persona_key: str, history: list) -> str:
    """Generate a short concluding line when both sides mostly agree."""
    try:
        from src.rag.prompts import get_persona_template
        from src.rag.llm_client import call_llm
        persona_prompt = get_persona_template(persona_key)
        history_block = _format_debate_history(history, max_items=4)
        user_prompt = (
            "You are closing a debate because both speakers largely agree.\n"
            f"Topic: {topic}\n"
            f"Recent points:\n{history_block}\n\n"
            "Give one concise concluding spoken line (max 22 words), "
            "summarizing the shared ground and ending the debate."
        )
        line = call_llm(persona_prompt, user_prompt, context="", temperature=0.4, max_tokens=40, stream=False)
        line = _clean_one_liner(line)
        if line:
            return line
    except Exception:
        pass
    return "It seems we broadly agree, so let us close the debate here."


def extract_debate_topic(text: str) -> str:
    """
    Detect if the user wants to start a debate and extract the topic.
    Handles many natural phrasings and transcription variations.
    """
    if not text:
        return ""
    lowered = text.lower().strip()
    # Strip common leading filler so we can match debate triggers
    import re
    stripped = re.sub(r"^(so |well |um |uh |okay |ok |so we )?", "", lowered)

    def normalize_topic(s: str) -> str:
        """Remove leading on/about and trailing punctuation."""
        s = s.strip(" .:,-?!;")
        for prefix in ("on ", "about "):
            if s.startswith(prefix):
                s = s[len(prefix):].strip()
                break
        return s.strip(" .:,-?!;") or ""

    # Direct patterns first for common spoken phrasing:
    # "can you debate on X", "could you debate about X", etc.
    direct_patterns = [
        r"\bcan you debate (?:on|about)\s+(.+)$",
        r"\bcould you debate (?:on|about)\s+(.+)$",
        r"\bcan we debate (?:on|about)\s+(.+)$",
        r"\bcould we debate (?:on|about)\s+(.+)$",
        r"\blet(?:'s| us)? debate (?:on|about)\s+(.+)$",
        r"\bdebate (?:on|about)\s+(.+)$",
    ]
    for pat in direct_patterns:
        m = re.search(pat, stripped)
        if m:
            topic = normalize_topic(m.group(1))
            if topic:
                return topic

    # Phrases that must appear (anywhere) to consider it a debate request
    debate_markers = [
        "debate on",
        "debate about",
        "can you debate on",
        "can you debate about",
        "could you debate on",
        "could you debate about",
        "have a debate on",
        "have a debate about",
        "let's debate",
        "lets debate",
        "let us debate",
        "want to debate",
        "wanna debate",
        "to debate",
        "have a debate",
        "start a debate",
        "can we debate",
        "could we debate",
        "can you debate",
        "could you debate",
        "debate ",
    ]

    has_debate = any(m in stripped for m in debate_markers)

    if not has_debate:
        return ""

    # Extract topic: prefer "debate on X" / "debate about X" (anywhere in text)
    for phrase in ("debate on", "debate about"):
        if phrase in stripped:
            idx = stripped.find(phrase)
            after = stripped[idx + len(phrase):].strip()
            topic = normalize_topic(after)
            if topic and len(topic) > 0:
                return topic

    # Then try prefix matches (longest first) so "have a debate about X" wins over "debate X"
    prefixes = [
        "have a debate about",
        "have a debate on",
        "let's debate on",
        "lets debate on",
        "let's debate about",
        "lets debate about",
        "debate on",
        "debate about",
        "want to debate on",
        "want to debate about",
        "have a debate",
        "let's debate",
        "lets debate",
        "let us debate",
        "start a debate",
        "can we debate",
        "could we debate",
        "can you debate",
        "could you debate",
        "want to debate",
        "wanna debate",
        "debate",
    ]
    for prefix in prefixes:
        if stripped.startswith(prefix):
            raw = stripped[len(prefix):].strip()
            topic = normalize_topic(raw)
            if topic:
                return topic

    # Fallback: look for "debate" and take the rest as topic (e.g. "I want to debate freedom")
    if "debate" in stripped:
        idx = stripped.rfind("debate")  # take last "debate" so we get the clause
        after = stripped[idx + 6:].strip()  # after "debate"
        topic = normalize_topic(after)
        if topic and len(topic.split()) <= 15:  # avoid grabbing a full sentence as topic
            return topic
    return ""


def _debate_word_bag(text: str) -> set:
    import re
    return set(re.findall(r"[a-zA-Z]+", (text or "").lower()))


def _debate_jaccard_words(a: str, b: str) -> float:
    wa, wb = _debate_word_bag(a), _debate_word_bag(b)
    if not wa or not wb:
        return 0.0
    inter = len(wa & wb)
    union = len(wa | wb)
    return inter / union if union else 0.0


def _debate_is_repetitive(new_text: str, history: list, persona_key: str) -> bool:
    """
    True if new_text largely echoes the same wording or the same claim as a prior
    avatar turn (not user lines). Used to trigger one regeneration.
    """
    new_text = (new_text or "").strip()
    if len(new_text) < 12:
        return False
    new_bag = _debate_word_bag(new_text)
    if len(new_bag) < 4:
        return False

    avatar_turns = [
        (h.get("persona_key"), (h.get("text") or "").strip())
        for h in history
        if h.get("persona_key") not in (None, "user") and (h.get("text") or "").strip()
    ]
    self_last = None
    for pk, txt in reversed(avatar_turns):
        if pk == persona_key:
            self_last = txt
            break

    for pk, prev in avatar_turns:
        j = _debate_jaccard_words(new_text, prev)
        if pk == persona_key:
            if j >= 0.52:
                return True
        else:
            if j >= 0.62:
                return True
        if len(new_bag) >= 8 and len(prev) >= 20:
            prev_bag = _debate_word_bag(prev)
            if prev_bag:
                overlap_ratio = len(new_bag & prev_bag) / len(new_bag)
                if overlap_ratio >= 0.82:
                    return True

    if self_last and _debate_jaccard_words(new_text, self_last) >= 0.45:
        n_norm = new_text.lower().translate(str.maketrans("", "", ".,;:!?\"'"))
        s_norm = self_last.lower().translate(str.maketrans("", "", ".,;:!?\"'"))
        if n_norm == s_norm or (len(n_norm) > 25 and n_norm in s_norm) or (len(s_norm) > 25 and s_norm in n_norm):
            return True

    return False


def generate_debate_response(topic: str, persona_key: str, history: list) -> str:
    """Generate a debate response using persona sources plus debate history."""
    from src.rag.prompts import get_persona_template, get_debate_voice_addendum
    from src.rag.retriever import retrieve
    from src.rag.llm_client import call_llm
    
    persona_name = PERSONAS[persona_key]["name"]
    system_prompt = get_persona_template(persona_key)
    hits = retrieve(topic, persona_key=persona_key, k=3)
    context = "\n\n".join([h[0][:400] for h in hits])
    history_block = _format_debate_history(history)
    self_history_block, other_history_block = _format_persona_history(history, persona_key)

    opponent_keys = {
        h.get("persona_key")
        for h in history
        if h.get("persona_key") not in (None, "user", persona_key)
    }
    voice_addendum = get_debate_voice_addendum(persona_key, opponent_keys)

    debate_instructions = (
        "Live debate — dialectical rules: "
        "(1) Add something substantively new: no recycling your own lines, no parroting the opponent without argumentative pushback or qualification. "
        "(2) Do not settle for restating convergence or divergence; prefer respectful friction—a pressure on their framework, a limit to yours, or a sharper distinction. "
        "(3) If you affirm part of their point, immediately introduce tension (counterexample, worry, or scope condition). "
        "(4) Two or three sentences; vivid, concrete where your persona allows. No chunk metadata.\n\n"
        f"{voice_addendum}"
    )

    def _build_full_prompt(instructions: str) -> str:
        fp = system_prompt
        if context:
            fp += f"\n\nContext:\n{context}\n"
        fp += (
            f"\nDebate topic: {topic}\n"
            f"Your previous points (do not repeat or paraphrase without adding substance):\n{self_history_block}\n\n"
            f"Opponent previous points (respond to; do not copy):\n{other_history_block}\n\n"
            f"Debate history:\n{history_block}\n\n"
            f"{instructions}\n\nAnswer:"
        )
        return fp

    full_prompt = _build_full_prompt(debate_instructions)
    allow_structural_refs = _allow_structural_refs(topic)
    answer = (call_llm(full_prompt, topic, context="", temperature=0.55, max_tokens=240, stream=False) or "").strip()
    answer = _clean_tts_chunk(answer, allow_structural_refs=allow_structural_refs)

    if history and answer and _debate_is_repetitive(answer, history, persona_key):
        retry_note = (
            " CRITICAL: Your last draft repeated an earlier line in this debate or restated the same idea. "
            "Produce a different reply: a new reason, counterexample, distinction, tension, or concession that opens a further angle. "
            "Forbidden: recycling sentences from 'Your previous points' or mirroring the opponent without argumentative addition."
        )
        answer = (
            call_llm(
                _build_full_prompt(debate_instructions + retry_note),
                topic,
                context="",
                temperature=0.72,
                max_tokens=260,
                stream=False,
            )
            or ""
        ).strip()
        answer = _clean_tts_chunk(answer, allow_structural_refs=allow_structural_refs)

    return answer


def run_debate(topic: str, persona_keys: list, avatar_windows: list = None, rounds: int = 2):
    """Run a short debate between personas with in-memory history."""
    history = []
    persona_keys = [p for p in persona_keys if p in PERSONAS]
    if not persona_keys:
        return

    _debate_log_session_start(topic, persona_keys)
    exit_reason = "completed"

    def _set_thinking_for_others(current_key: str, enabled: bool):
        if not avatar_windows:
            return
        for av in avatar_windows:
            if av.get("persona_key") != current_key:
                try:
                    if enabled:
                        av["window"].start_thinking()
                    else:
                        av["window"].stop_thinking()
                except Exception:
                    pass

    try:
        # Debate mode: after each avatar stops speaking, go to thinking (not idle) for smooth transition
        if avatar_windows:
            for av in avatar_windows:
                try:
                    av["window"]._transition_to_thinking_after_speak = True
                except Exception:
                    pass
            # Put all avatars in thinking so "others" are visible before first speaker
            for av in avatar_windows:
                try:
                    av["window"].start_thinking()
                except Exception:
                    pass
            time.sleep(0.2)  # Let main thread process start_thinking before we continue
        debate_ended = False
        target = None
        for round_idx in range(rounds):
            round_start = len(history)
            for persona_key in persona_keys:
                persona_name = PERSONAS[persona_key]["name"]
                print(f"🎙️ {persona_name} debating...")
                response = generate_debate_response(topic, persona_key, history)
                allow_structural_refs = _allow_structural_refs(topic)
                response = _clean_tts_chunk(response or "", allow_structural_refs=allow_structural_refs)
                if response:
                    history.append({"persona_key": persona_key, "persona_name": persona_name, "text": response})
                    _debate_log_turn(persona_name, response)
                # Speak via target avatar if available
                interrupted = False
                if avatar_windows:
                    target = None
                    for av in avatar_windows:
                        if av["persona_key"] == persona_key:
                            target = av
                            break
                    if target:
                        _set_thinking_for_others(persona_key, True)
                        time.sleep(0.15)  # Let main thread show thinking on others before speaker starts
                        # Ensure current speaker is not in thinking state
                        try:
                            target["window"].stop_thinking()
                        except Exception:
                            pass
                        interrupted = speak_direct(response, avatar_window=target["window"], persona_key=persona_key)
                    else:
                        interrupted = speak_direct(response, persona_key=persona_key)
                else:
                    interrupted = speak_direct(response, persona_key=persona_key)

                # Interruption policy:
                # Ask for interjection. "No" => resume debate. Any input => include in history.
                if interrupted:
                    interjection = _capture_interruption_followup(
                        persona_key=persona_key,
                        avatar_window=target["window"] if (avatar_windows and target) else None,
                        avatar_windows=avatar_windows,
                    )
                    if interjection not in (None, ""):
                        interjection_lower = interjection.lower().strip()
                        if is_end_debate_phrase(interjection_lower):
                            _debate_log_turn(
                                "User",
                                f"[ended debate] {interjection.strip()}",
                            )
                            speak_direct(
                                "Understood. I will end the debate here.",
                                avatar_window=target["window"] if (avatar_windows and target) else None,
                                persona_key=persona_key,
                            )
                            debate_ended = True
                            exit_reason = "user_ended_early"
                            break
                        if is_goodbye_phrase(interjection_lower):
                            import random
                            farewell = random.choice(FAREWELL_PHRASES)
                            _debate_log_turn(
                                "User",
                                f"[goodbye] {interjection.strip()}",
                            )
                            _debate_log_turn(persona_name, farewell)
                            if avatar_windows and target:
                                speak_direct(farewell, avatar_window=target["window"], persona_key=persona_key)
                            else:
                                speak_direct(farewell, persona_key=persona_key)
                            debate_ended = True
                            exit_reason = "user_ended_early"
                            break
                        history.append({"persona_key": "user", "persona_name": "User", "text": interjection})
                        _debate_log_turn("User", interjection)

            if debate_ended:
                break

            # If in first round both sides largely agree, stop early with a closing line from last speaker.
            if round_idx == 0 and len(persona_keys) >= 2:
                first_round = history[round_start:]
                if len(first_round) >= 2:
                    a = first_round[-2]
                    b = first_round[-1]
                    if _responses_mean_agreement(topic, a.get("persona_name", "A"), a.get("text", ""), b.get("persona_name", "B"), b.get("text", "")):
                        closing_key = b.get("persona_key")
                        closing_name = b.get("persona_name", "Speaker")
                        closing = _generate_debate_conclusion(topic, closing_key, history)
                        print(f"🧾 {closing_name} concluding debate (shared position detected)...")
                        _debate_log_turn(closing_name, closing)
                        exit_reason = "agreement_conclusion"
                        if avatar_windows:
                            target = None
                            for av in avatar_windows:
                                if av.get("persona_key") == closing_key:
                                    target = av
                                    break
                            if target:
                                _set_thinking_for_others(closing_key, True)
                                try:
                                    target["window"].stop_thinking()
                                except Exception:
                                    pass
                                speak_direct(closing, avatar_window=target["window"], persona_key=closing_key)
                            else:
                                speak_direct(closing, persona_key=closing_key)
                        else:
                            speak_direct(closing, persona_key=closing_key)
                        break
        if debate_ended:
            return
        # Debate finished: clear flag and stop all thinking animations
        if avatar_windows:
            for av in avatar_windows:
                try:
                    av["window"]._transition_to_thinking_after_speak = False
                    av["window"].stop_thinking()
                except Exception:
                    pass
    finally:
        _debate_log_session_end(exit_reason)




def voice_loop():
    """Voice conversation loop - runs in background thread when avatar is active."""
    global _selected_voice_ids
    
    # Initialize vector DB for faster retrieval
    from src.rag.retriever import initialize_vector_db
    initialize_vector_db()
    
    # Wait a moment for avatar window to fully initialize
    time.sleep(1)
    
    _initialize_persona_voice_mapping()
    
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
            
            # Check if question is empty or only wake/greeting words (natural acknowledgment needed)
            question_lower = question.lower().strip() if question else ""
            is_only_wake_word = is_wake_or_greeting_only(question_lower, persona)
            
            if is_only_wake_word:
                # Casual acknowledgment when only wake word is detected
                persona_name = PERSONAS[persona]['name']
                acknowledgment_phrases = [
                    "Greetings.",
                    "Hey, what's up?",
                    "Hey there, what can I do for you?",
                    "Hey, what's going on?",
                    "Hey, how can I help?",
                    "Hey, what's on your mind?",
                ]
                import random
                acknowledgment = random.choice(acknowledgment_phrases)
                print(f"💬 {persona_name}: {acknowledgment}")
                
                # Speak the acknowledgment directly (no retrieval/LLM)
                speak_direct(acknowledgment, persona_key=persona)
                
                # Enter active conversation mode - keep listening without wake word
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

                        # Greeting-only in active mode: keep it short, do not trigger full answer.
                        if is_wake_or_greeting_only(question_lower, persona):
                            short_ack = "Yes?"
                            print(f"💬 {persona_name}: {short_ack}")
                            speak_direct(short_ack, persona_key=persona)
                            continue
                        
                        # Check for goodbye phrases to exit active mode
                        if is_goodbye_phrase(question_lower):
                            import random
                            farewell = random.choice(FAREWELL_PHRASES)
                            print(f"👋 {persona_name}: {farewell}")
                            speak_direct(farewell, persona_key=persona)
                            break

                        # Debate mode trigger (single-avatar loop uses all personas)
                        topic = extract_debate_topic(question)
                        if topic:
                            start_debate_humanlike(topic, persona, list(PERSONAS.keys()))
                            continue
                        
                        if 'switch' in question_lower or 'change avatar' in question_lower:
                            # Switch persona
                            persona = "weber" if persona == "tocqueville" else "tocqueville"
                            persona_name = PERSONAS[persona]['name']
                            print(f"✅ Switched to {persona_name}\n")
                            continue
                        
                        # Process the question
                        print(f"🎯 {persona_name} responding...")
                        interrupted = respond_humanlike(question, persona)
                        if interrupted:
                            interjection = _capture_interruption_followup(persona_key=persona)
                            if interjection not in (None, ""):
                                interjection_lower = interjection.lower().strip()
                                if is_goodbye_phrase(interjection_lower):
                                    import random
                                    farewell = random.choice(FAREWELL_PHRASES)
                                    print(f"👋 {persona_name}: {farewell}")
                                    speak_direct(farewell, persona_key=persona)
                                    break
                                topic = extract_debate_topic(interjection)
                                if topic:
                                    start_debate_humanlike(topic, persona, list(PERSONAS.keys()))
                                    continue
                                print(f"🎯 {persona_name} responding to your interjection...")
                                respond_humanlike(interjection, persona)
                        
                        # Small pause before next listening cycle
                        time.sleep(0.5)
                        
                    except KeyboardInterrupt:
                        print("\n👋 Goodbye!")
                        break
                    except KeyboardInterrupt:
                        print("\n👋 Goodbye!")
                        break
                    except Exception as e:
                        print(f"⚠️  Error: {e}")
                        import traceback
                        traceback.print_exc()
                        print("\nContinuing...")
                # After exiting active mode, return to wake word listening
                continue
            
            # If question was provided with wake word, process it directly
            question_lower = question.lower().strip()
            if is_goodbye_phrase(question_lower):
                import random
                farewell = random.choice(FAREWELL_PHRASES)
                print(f"👋 {farewell}")
                speak_direct(farewell, persona_key=persona)
                continue

            topic = extract_debate_topic(question)
            if topic:
                start_debate_humanlike(topic, persona, list(PERSONAS.keys()))
                continue
            
            if 'switch' in question_lower or 'change avatar' in question_lower:
                # Switch persona
                persona = "weber" if persona == "tocqueville" else "tocqueville"
                persona_name = PERSONAS[persona]['name']
                print(f"✅ Switched to {persona_name}\n")
                continue
            
            # Get answer and speak it directly (live conversation)
            interrupted = respond_humanlike(question, persona)
            if interrupted:
                interjection = _capture_interruption_followup(persona_key=persona)
                if interjection not in (None, ""):
                    interjection_lower = interjection.lower().strip()
                    if is_goodbye_phrase(interjection_lower):
                        import random
                        farewell = random.choice(FAREWELL_PHRASES)
                        print(f"👋 {farewell}")
                        speak_direct(farewell, persona_key=persona)
                        continue
                    topic = extract_debate_topic(interjection)
                    if topic:
                        start_debate_humanlike(topic, persona, list(PERSONAS.keys()))
                        continue
                    print(f"🎯 {persona_name} responding to your interjection...")
                    respond_humanlike(interjection, persona)
            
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

                    # Greeting-only in active mode: keep it short, do not trigger full answer.
                    if is_wake_or_greeting_only(question_lower, persona):
                        short_ack = "Yes?"
                        print(f"💬 {persona_name}: {short_ack}")
                        speak_direct(short_ack, persona_key=persona)
                        continue
                    
                    # Check for goodbye phrases to exit active mode
                    if is_goodbye_phrase(question_lower):
                        import random
                        farewell = random.choice(FAREWELL_PHRASES)
                        print(f"👋 {persona_name}: {farewell}")
                        speak_direct(farewell, persona_key=persona)
                        break
                    
                    if 'switch' in question_lower or 'change avatar' in question_lower:
                        # Switch persona
                        persona = "weber" if persona == "tocqueville" else "tocqueville"
                        persona_name = PERSONAS[persona]['name']
                        print(f"✅ Switched to {persona_name}\n")
                        continue
                    
                    # Process the question
                    print(f"🎯 {persona_name} responding...")
                    interrupted = respond_humanlike(question, persona)
                    if interrupted:
                        interjection = _capture_interruption_followup(persona_key=persona)
                        if interjection not in (None, ""):
                            interjection_lower = interjection.lower().strip()
                            if is_goodbye_phrase(interjection_lower):
                                import random
                                farewell = random.choice(FAREWELL_PHRASES)
                                print(f"👋 {persona_name}: {farewell}")
                                speak_direct(farewell, persona_key=persona)
                                break
                            topic = extract_debate_topic(interjection)
                            if topic:
                                start_debate_humanlike(topic, persona, list(PERSONAS.keys()))
                                continue
                            print(f"🎯 {persona_name} responding to your interjection...")
                            respond_humanlike(interjection, persona)
                    
                    # Small pause before next listening cycle
                    time.sleep(0.5)
                    
                except KeyboardInterrupt:
                    print("\n👋 Goodbye!")
                    break
                except Exception as e:
                    print(f"⚠️  Error: {e}")
                    import traceback
                    traceback.print_exc()
                    print("\nContinuing...")
                    
                    # After exiting active mode, continue outer loop (back to wake word listening)
                    continue
                continue
            
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"⚠️  Error in voice loop: {e}")
            import traceback
            traceback.print_exc()
            print("\nContinuing...")
        except Exception as e:
            print(f"⚠️  Error in multi-avatar loop: {e}")
            import traceback
            traceback.print_exc()
            print("\nContinuing...")


def multi_avatar_voice_loop(avatar_windows):
    """
    Shared voice loop for multiple avatars.
    Listens for wake words and routes questions to the correct avatar.
    
    Args:
        avatar_windows: List of dicts with 'window', 'persona_key', and 'signals' keys
    """
    global _selected_voice_ids
    
    # Initialize vector DB for faster retrieval
    from src.rag.retriever import initialize_vector_db
    initialize_vector_db()
    
    # Wait a moment for avatar windows to fully initialize
    time.sleep(1)
    
    _initialize_persona_voice_mapping()
    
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
            question, detected_persona = listen_for_question(all_persona_keys, avatar_windows=avatar_windows)
            if not detected_persona:
                continue
            
            # Find the avatar window for the detected persona
            target_avatar = None
            for av in avatar_windows:
                if av['persona_key'] == detected_persona:
                    target_avatar = av
                    break
            
            if not target_avatar:
                print(f"⚠️  Avatar for {detected_persona} not found. Try again.\n")
                continue
            
            # Check if question is empty or only wake/greeting words (natural acknowledgment needed)
            question_lower = question.lower().strip() if question else ""
            is_only_wake_word = is_wake_or_greeting_only(question_lower, detected_persona)
            
            if is_only_wake_word:
                # Casual acknowledgment when only wake word is detected
                persona_name = PERSONAS[detected_persona]['name']
                acknowledgment_phrases = [
                    "Greetings.",
                    "Hey, what's up?",
                    "Hey there, what can I do for you?",
                    "Hey, what's going on?",
                    "Hey, how can I help?",
                    "Hey, what's on your mind?",
                ]
                import random
                acknowledgment = random.choice(acknowledgment_phrases)
                print(f"💬 {persona_name}: {acknowledgment}")
                
                # Speak the acknowledgment directly (no retrieval/LLM)
                speak_direct(acknowledgment, avatar_window=target_avatar['window'], persona_key=detected_persona)
                
                # Enter active conversation mode - keep listening without wake word
                print(f"✅ {persona_name} is now active. Keep talking! (Say 'okay thanks' or 'okay bye' to exit)\n")
                
                # Active conversation loop - no wake word required
                while True:
                    try:
                        # Listen directly without wake word (active mode)
                        question, _ = listen_for_question(
                            [detected_persona],
                            require_wake_word=False,
                            avatar_window=target_avatar["window"],
                        )
                        
                        if not question:
                            print("⚠️  No speech detected. Try again.\n")
                            continue
                        
                        question_lower = question.lower().strip()

                        # Greeting-only in active mode: keep it short, do not trigger full answer.
                        if is_wake_or_greeting_only(question_lower, detected_persona):
                            short_ack = "Yes?"
                            print(f"💬 {persona_name}: {short_ack}")
                            speak_direct(short_ack, avatar_window=target_avatar['window'], persona_key=detected_persona)
                            continue
                        
                        # Check for goodbye phrases to exit active mode
                        if is_goodbye_phrase(question_lower):
                            import random
                            farewell = random.choice(FAREWELL_PHRASES)
                            print(f"👋 {persona_name}: {farewell}")
                            speak_direct(farewell, avatar_window=target_avatar['window'], persona_key=detected_persona)
                            break

                        # Debate mode trigger (multi-avatar)
                        topic = extract_debate_topic(question)
                        if topic:
                            persona_keys = [av["persona_key"] for av in avatar_windows]
                            start_debate_humanlike(
                                topic,
                                detected_persona,
                                persona_keys,
                                avatar_window=target_avatar['window'],
                                avatar_windows=avatar_windows,
                            )
                            continue
                        
                        # Process the question
                        persona_name = PERSONAS[detected_persona]['name']
                        print(f"🎯 {persona_name} responding...")
                        
                        interrupted = respond_humanlike(question, detected_persona, avatar_window=target_avatar['window'])
                        if interrupted:
                            interjection = _capture_interruption_followup(
                                persona_key=detected_persona,
                                avatar_window=target_avatar['window'],
                                avatar_windows=avatar_windows,
                            )
                            if interjection not in (None, ""):
                                interjection_lower = interjection.lower().strip()
                                if is_goodbye_phrase(interjection_lower):
                                    import random
                                    farewell = random.choice(FAREWELL_PHRASES)
                                    print(f"👋 {persona_name}: {farewell}")
                                    speak_direct(farewell, avatar_window=target_avatar['window'], persona_key=detected_persona)
                                    break
                                topic = extract_debate_topic(interjection)
                                if topic:
                                    persona_keys = [av["persona_key"] for av in avatar_windows]
                                    start_debate_humanlike(
                                        topic,
                                        detected_persona,
                                        persona_keys,
                                        avatar_window=target_avatar['window'],
                                        avatar_windows=avatar_windows,
                                    )
                                    continue
                                print(f"🎯 {persona_name} responding to your interjection...")
                                respond_humanlike(interjection, detected_persona, avatar_window=target_avatar['window'])
                        
                        # Small pause before next listening cycle
                        time.sleep(0.5)
                        
                    except KeyboardInterrupt:
                        print("\n👋 Goodbye!")
                        break
                # After exiting active mode, return to wake word listening
                continue
            
            # If question was provided with wake word, process it directly
            question_lower = question.lower().strip()
            if is_goodbye_phrase(question_lower):
                import random
                farewell = random.choice(FAREWELL_PHRASES)
                print(f"👋 {farewell}")
                speak_direct(farewell, avatar_window=target_avatar['window'], persona_key=detected_persona)
                continue

            topic = extract_debate_topic(question)
            if topic:
                persona_keys = [av["persona_key"] for av in avatar_windows]
                start_debate_humanlike(
                    topic,
                    detected_persona,
                    persona_keys,
                    avatar_window=target_avatar['window'],
                    avatar_windows=avatar_windows,
                )
                continue
            
            # Get answer and speak it using the target avatar's window
            persona_name = PERSONAS[detected_persona]['name']
            print(f"🎯 Routing to {persona_name}")
            
            interrupted = respond_humanlike(question, detected_persona, avatar_window=target_avatar['window'])
            if interrupted:
                interjection = _capture_interruption_followup(
                    persona_key=detected_persona,
                    avatar_window=target_avatar['window'],
                    avatar_windows=avatar_windows,
                )
                if interjection not in (None, ""):
                    interjection_lower = interjection.lower().strip()
                    if is_goodbye_phrase(interjection_lower):
                        import random
                        farewell = random.choice(FAREWELL_PHRASES)
                        print(f"👋 {farewell}")
                        speak_direct(farewell, avatar_window=target_avatar['window'], persona_key=detected_persona)
                        continue
                    topic = extract_debate_topic(interjection)
                    if topic:
                        persona_keys = [av["persona_key"] for av in avatar_windows]
                        start_debate_humanlike(
                            topic,
                            detected_persona,
                            persona_keys,
                            avatar_window=target_avatar['window'],
                            avatar_windows=avatar_windows,
                        )
                    else:
                        print(f"🎯 {persona_name} responding to your interjection...")
                        respond_humanlike(interjection, detected_persona, avatar_window=target_avatar['window'])
            
            # After responding, enter active conversation mode
            print(f"✅ {persona_name} is now active. Keep talking! (Say 'okay thanks' or 'okay bye' to exit)\n")
            
            # Active conversation loop - no wake word required
            while True:
                try:
                    # Listen directly without wake word (active mode)
                    question, _ = listen_for_question(
                        [detected_persona],
                        require_wake_word=False,
                        avatar_window=target_avatar["window"],
                    )
                    
                    if not question:
                        print("⚠️  No speech detected. Try again.\n")
                        continue
                    
                    question_lower = question.lower().strip()

                    # Greeting-only in active mode: keep it short, do not trigger full answer.
                    if is_wake_or_greeting_only(question_lower, detected_persona):
                        short_ack = "Yes?"
                        print(f"💬 {persona_name}: {short_ack}")
                        speak_direct(short_ack, avatar_window=target_avatar['window'], persona_key=detected_persona)
                        continue
                    
                    # Check for goodbye phrases to exit active mode
                    if is_goodbye_phrase(question_lower):
                        import random
                        farewell = random.choice(FAREWELL_PHRASES)
                        print(f"👋 {persona_name}: {farewell}")
                        speak_direct(farewell, avatar_window=target_avatar['window'], persona_key=detected_persona)
                        break

                    # Process the question
                    print(f"🎯 {persona_name} responding...")
                    interrupted = respond_humanlike(question, detected_persona, avatar_window=target_avatar['window'])
                    if interrupted:
                        interjection = _capture_interruption_followup(
                            persona_key=detected_persona,
                            avatar_window=target_avatar['window'],
                            avatar_windows=avatar_windows,
                        )
                        if interjection not in (None, ""):
                            interjection_lower = interjection.lower().strip()
                            if is_goodbye_phrase(interjection_lower):
                                import random
                                farewell = random.choice(FAREWELL_PHRASES)
                                print(f"👋 {persona_name}: {farewell}")
                                speak_direct(farewell, avatar_window=target_avatar['window'], persona_key=detected_persona)
                                break
                            topic = extract_debate_topic(interjection)
                            if topic:
                                persona_keys = [av["persona_key"] for av in avatar_windows]
                                start_debate_humanlike(
                                    topic,
                                    detected_persona,
                                    persona_keys,
                                    avatar_window=target_avatar['window'],
                                    avatar_windows=avatar_windows,
                                )
                                continue
                            print(f"🎯 {persona_name} responding to your interjection...")
                            respond_humanlike(interjection, detected_persona, avatar_window=target_avatar['window'])
                    
                    # Small pause before next listening cycle
                    time.sleep(0.5)
                    
                except KeyboardInterrupt:
                    print("\n👋 Goodbye!")
                    break
            
        except KeyboardInterrupt:
            print("\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"⚠️  Error in multi-avatar loop: {e}")
            import traceback
            traceback.print_exc()
            print("\nContinuing...")


def check_ollama_running() -> bool:
    """Check Ollama only when it is the selected LLM provider."""
    if settings.llm_provider.lower() != "ollama":
        return True
    try:
        response = requests.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=2)
        return response.status_code == 200
    except requests.RequestException:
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



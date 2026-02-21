"""Simple Python TTS using pyttsx3 (local, no API needed)."""

import os
import pathlib
from typing import Optional, List, Dict
from src.config import settings


def generate_speech(text: str, output_path: Optional[str] = None, voice_gender: str = "male") -> str:
    """
    Generate speech audio using pyttsx3 (local TTS, no API needed).
    
    Args:
        text: Text to convert to speech
        output_path: Optional path to save audio file
        voice_gender: "male" or "female" (if available)
        
    Returns:
        Path to generated audio file
        
    Raises:
        RuntimeError: If TTS fails
    """
    try:
        import pyttsx3
    except ImportError:
        raise RuntimeError("pyttsx3 not installed. Install with: pip install pyttsx3")
    
    # Create output directory
    if output_path is None:
        output_dir = pathlib.Path("src/outputs/audio")
        output_dir.mkdir(parents=True, exist_ok=True)
        import uuid
        output_path = output_dir / f"speech_{uuid.uuid4().hex[:8]}.mp3"
    else:
        output_path = pathlib.Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        engine = pyttsx3.init()
        
        # Set voice properties - check gender attribute (macOS) or name (Windows/Linux)
        voices = engine.getProperty('voices')
        if voices:
            found = False
            for voice in voices:
                # Check gender attribute (macOS)
                if hasattr(voice, 'gender'):
                    gender_str = str(voice.gender)
                    if voice_gender.lower() == "male" and "male" in gender_str.lower():
                        engine.setProperty('voice', voice.id)
                        found = True
                        break
                    elif voice_gender.lower() == "female" and "female" in gender_str.lower():
                        engine.setProperty('voice', voice.id)
                        found = True
                        break
                # Fallback: check name (Windows/Linux)
                elif voice_gender.lower() == "male" and "male" in voice.name.lower():
                    engine.setProperty('voice', voice.id)
                    found = True
                    break
                elif voice_gender.lower() == "female" and "female" in voice.name.lower():
                    engine.setProperty('voice', voice.id)
                    found = True
                    break
            
            # If no match found, try to find a default male voice by name
            if not found and voice_gender.lower() == "male":
                # Try common male voice names on macOS
                male_voice_names = ["daniel", "thomas", "aman", "fred", "xander", "rishi"]
                for voice in voices:
                    if any(name in voice.name.lower() for name in male_voice_names):
                        engine.setProperty('voice', voice.id)
                        break
        
        # Set speech rate (words per minute) - faster for natural conversation
        engine.setProperty('rate', 190)  # Increased for natural conversation speed
        
        # Set volume (0.0 to 1.0)
        engine.setProperty('volume', 0.9)
        
        # Save to file
        engine.save_to_file(text, str(output_path))
        engine.runAndWait()
        
        return str(output_path)
    except Exception as e:
        raise RuntimeError(f"TTS error: {str(e)}")


def get_american_male_voices() -> List[Dict]:
    """
    Get list of American English voices that sound male.
    Includes voices marked as male, and some neuter voices that sound male.
    
    Returns:
        List of voice dictionaries with 'name' and 'id'
    """
    try:
        import pyttsx3
    except ImportError:
        return []
    
    engine = pyttsx3.init()
    voices = engine.getProperty('voices')
    
    american_voices = []
    for voice in voices:
        gender_str = str(getattr(voice, 'gender', ''))
        name_lower = voice.name.lower()
        id_lower = voice.id.lower()
        
        # Check if it's American English
        is_american = ('en-us' in id_lower or 'en-US' in id_lower or 
                       'english (us)' in name_lower or 'english (u.s.)' in name_lower or
                       'english (united states)' in name_lower)
        
        if is_american:
            # Exclude female voices
            is_female = 'female' in gender_str.lower()
            if not is_female:
                # Include male voices and neuter voices that typically sound male
                is_male = 'male' in gender_str.lower()
                sounds_male = any(name in name_lower for name in ['reed', 'eddy', 'rocko', 'ralph', 'fred', 'grandpa'])
                
                if is_male or sounds_male:
                    american_voices.append({
                        'name': voice.name,
                        'id': voice.id,
                        'gender': gender_str
                    })
    
    return american_voices


def select_voice_interactive() -> Optional[str]:
    """
    Interactive voice selection for American male voices.
    
    Returns:
        Voice ID to use, or None if cancelled
    """
    voices = get_american_male_voices()
    
    if not voices:
        print("⚠️  No American male voices found. Using default voice.")
        return None
    
    print("\n" + "=" * 70)
    print("Select an American Male Voice:")
    print("=" * 70)
    for i, voice in enumerate(voices, 1):
        gender_display = "Male" if "male" in voice.get('gender', '').lower() else "Neuter (sounds male)"
        print(f"{i}. {voice['name']} ({gender_display})")
    print("=" * 70)
    print("\n💡 Tip: Reed, Eddy, and Rocko are popular choices for male voices")
    
    while True:
        try:
            choice = input(f"\nEnter choice (1-{len(voices)}) or 'skip' to use default: ").strip()
            
            if choice.lower() == 'skip':
                return None
            
            idx = int(choice) - 1
            if 0 <= idx < len(voices):
                selected = voices[idx]
                print(f"✅ Selected: {selected['name']}")
                return selected['id']
            else:
                print(f"❌ Please enter a number between 1 and {len(voices)}")
        except ValueError:
            print("❌ Please enter a valid number or 'skip'")
        except KeyboardInterrupt:
            print("\n⚠️  Using default voice")
            return None


# Global TTS engine (singleton to prevent overlapping audio)
_tts_engine = None
_tts_engine_voice_id = None


def _get_tts_engine(voice_id: Optional[str] = None):
    """Get or create the singleton TTS engine."""
    global _tts_engine, _tts_engine_voice_id
    
    try:
        import pyttsx3
    except ImportError:
        raise RuntimeError("pyttsx3 not installed. Install with: pip install pyttsx3")
    
    # Create engine if it doesn't exist
    if _tts_engine is None:
        _tts_engine = pyttsx3.init()
        _tts_engine.setProperty('rate', 210)
        _tts_engine.setProperty('volume', 0.9)
    
    # Update voice if changed
    if voice_id and voice_id != _tts_engine_voice_id:
        _tts_engine.setProperty('voice', voice_id)
        _tts_engine_voice_id = voice_id
    
    return _tts_engine


def speak_text(text: str, voice_gender: str = "male", voice_id: Optional[str] = None, use_gtts: bool = False):
    """
    Speak text directly (doesn't save to file).
    
    Args:
        text: Text to speak
        voice_gender: "male" or "female"
        voice_id: Optional specific voice ID to use (if None, will auto-select)
        use_gtts: If True, use Google TTS (better quality but no gender control), else use pyttsx3
    """
    global _tts_engine_voice_id

    if (settings.tts_provider or "").lower() == "vapi":
        try:
            import sounddevice as sd
            import soundfile as sf
            from src.tts.vapi_client import synthesize_speech_wav
            wav_path = synthesize_speech_wav(text, voice_id=voice_id)
            audio_data, sample_rate = sf.read(wav_path)
            sd.play(audio_data, sample_rate)
            sd.wait()
            return
        except Exception as e:
            print(f"⚠️  Vapi TTS failed, falling back to pyttsx3: {e}")
    
    # Get singleton engine (prevents overlapping audio from multiple engines)
    engine = _get_tts_engine(voice_id)
    
    # If no voice_id provided, try to auto-select one (only on first call)
    if not voice_id and _tts_engine_voice_id is None:
        voices = engine.getProperty('voices')
        if voices:
            # Prioritize: Reed, Eddy, Rocko (American male voices)
            preferred_voices = ["reed", "eddy", "rocko"]
            for pref_name in preferred_voices:
                for voice in voices:
                    id_lower = voice.id.lower()
                    name_lower = voice.name.lower()
                    is_american = ('en-us' in id_lower or 'en-US' in id_lower)
                    if is_american and pref_name in name_lower:
                        engine.setProperty('voice', voice.id)
                        _tts_engine_voice_id = voice.id
                        break
                if _tts_engine_voice_id:
                    break
    
    # Speak the text (engine is reused, no overlapping)
    import time
    start_time = time.time()
    print(f"🔊 [TTS] Speaking: '{text[:50]}...' " if len(text) > 50 else f"🔊 [TTS] Speaking: '{text}'")
    engine.say(text)
    engine.runAndWait()
    elapsed = time.time() - start_time
    print(f"🔊 [TTS] Done in {elapsed:.2f}s")


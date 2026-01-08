"""Test imports for new dependencies"""
import sys

print("Testing imports...\n")

# Test faster-whisper
try:
    from faster_whisper import WhisperModel
    print("✅ faster-whisper: OK")
except ImportError as e:
    print(f"❌ faster-whisper: {e}")

# Test silero-vad
try:
    from silero_vad import load_silero_vad
    print("✅ silero-vad: OK")
except ImportError as e:
    print(f"❌ silero-vad: {e}")

# Test piper-tts
try:
    from piper import PiperVoice
    print("✅ piper-tts: OK")
except ImportError as e:
    print(f"❌ piper-tts: {e}")

# Test existing dependencies
try:
    import sounddevice as sd
    print("✅ sounddevice: OK")
except ImportError as e:
    print(f"❌ sounddevice: {e}")

try:
    import pyttsx3
    print("✅ pyttsx3 (fallback): OK")
except ImportError as e:
    print(f"⚠️  pyttsx3 (fallback): {e}")

print("\n✅ Import test complete")

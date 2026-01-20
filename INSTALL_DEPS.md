# Installing New Dependencies

Run this command to install all new dependencies in your virtual environment:

```bash
cd /Users/tirthshah/Desktop/PersonalGit/zoom-avatar
source venv/bin/activate
pip install -r requirements.txt
```

Or install individually:

```bash
source venv/bin/activate

# Install faster-whisper (4x faster than openai-whisper)
pip install faster-whisper

# Install silero-vad (Voice Activity Detection)
pip install silero-vad

# Install piper-tts (High-quality neural TTS)
pip install piper-tts
# If that fails, try: pip install piper
```

## Verify Installation

```bash
source venv/bin/activate
python -c "from faster_whisper import WhisperModel; print('✅ faster-whisper OK')"
python -c "from silero_vad import load_silero_vad; print('✅ silero-vad OK')"
python -c "from piper import PiperVoice; print('✅ piper-tts OK')"
```

## Fallbacks

The code has fallbacks built in:
- If `faster-whisper` is not installed, it will try `openai-whisper`
- If `silero-vad` is not installed, it will use energy-based VAD
- If `piper-tts` is not installed, it will use `pyttsx3`

So the application will work even if some packages are missing, but performance will be better with all packages installed.



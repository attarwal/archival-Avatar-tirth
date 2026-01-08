#!/bin/bash
# Install new dependencies in venv
cd /Users/tirthshah/Desktop/PersonalGit/zoom-avatar
source venv/bin/activate

echo "Installing faster-whisper..."
pip install faster-whisper

echo "Installing silero-vad..."
pip install silero-vad

echo "Installing piper (TTS)..."
pip install piper-tts || pip install piper || echo "⚠️  Piper TTS installation failed - will use pyttsx3 fallback"

echo "Verifying installations..."
pip list | grep -E "faster-whisper|silero|piper"

echo "✅ Done!"

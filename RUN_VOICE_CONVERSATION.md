# How to Run Voice Conversation

## Quick Start

### Step 1: Start the Server (in Terminal 1)
```bash
cd /Users/tirthshah/Desktop/PersonalGit/zoom-avatar
source venv/bin/activate
uvicorn src.server.main:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal running.

### Step 2: Start Voice Conversation (in Terminal 2)
```bash
cd /Users/tirthshah/Desktop/PersonalGit/zoom-avatar
source venv/bin/activate
python -m src.voice_interaction
```

### Step 3: Start Talking!
- The script will say "🎤 Listening for 5 seconds... (speak now)"
- **Speak your question** into your microphone
- Wait for the avatar to respond by speaking
- Speak again for the next question
- Say "quit" or "goodbye" to exit

## What You'll See

```
======================================================================
🎭 Philosophy Avatar Voice Assistant
======================================================================
VOICE CONVERSATION MODE - Speak naturally like talking to a human
======================================================================
✅ Server is running

🎤 Current avatar: Alexis de Tocqueville

💬 You are now in a voice conversation with Alexis de Tocqueville.
   - Speak your questions naturally
   - The avatar will listen and respond by speaking
   - Press Ctrl+C to exit

======================================================================
🎤 Listening...
🎤 Listening for 5 seconds... (speak now)
✅ Recording complete
🔄 Transcribing...
💬 You said: What is democracy?
🤔 Alexis de Tocqueville is thinking...
💬 Alexis de Tocqueville: Democracy, as I have observed...
🔊 Speaking now...
✅ Alexis de Tocqueville finished speaking.

🎤 Listening...
```

## Troubleshooting

### "Server is NOT running!"
- Make sure you started the server in Terminal 1
- Check: `curl http://localhost:8000/` should return JSON

### "No speech detected"
- Check your microphone permissions
- Speak louder or closer to the mic
- Make sure your mic is working (test in another app)

### "Connection refused"
- Make sure Ollama is running: `ollama serve`
- Check server is running on port 8000

## Commands

- **Speak naturally** → Avatar responds
- **Say "switch"** → Change to Weber
- **Say "quit" or "goodbye"** → Exit
- **Ctrl+C** → Force exit




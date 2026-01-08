# Current Workflow - Voice Conversation System

## Overview
Real-time voice conversation with philosophy avatars (Tocqueville/Weber) using streaming responses for natural dialogue, with animated avatar window.

## Complete Workflow

### 1. Startup (`python -m src.voice_interaction`)
```
✅ Check server is running (http://localhost:8000)
✅ Launch avatar window (PyQt5, stays on top)
✅ Auto-select Reed voice (American male, no prompt)
✅ Initialize conversation loop
```

### 2. User Speaks (Each Turn)
```
🎤 Record audio (5 seconds)
   ↓
🔄 Whisper ASR transcribes speech → text
   ↓
💬 Display: "You said: [transcribed text]"
```

### 3. Avatar Response Generation (Streaming)
```
🤔 Retrieve 2 chunks from vector DB
   ↓
📝 Prepare system prompt (Tocqueville/Weber persona)
   ↓
🌊 Stream LLM response token-by-token via Ollama HTTP API
   ↓
💬 As each sentence completes (ends with . ! ?)
   ↓
🎭 Trigger AvatarWindow.start_speaking() → Animation loop starts
   ↓
🔊 pyttsx3 speaks sentence
   ↓
🎭 Trigger AvatarWindow.stop_speaking() → Return to idle
   ↓
✅ Continue until all sentences spoken
```

### 4. Technical Details

**Voice Input:**
- Microphone recording: 5 seconds
- ASR: Whisper (local, `base` model)
- Audio format: WAV (16kHz, mono)

**Response Generation:**
- Retrieval: 2 chunks from ChromaDB (fast)
- Context: 300 chars per chunk (minimal for speed)
- LLM: Ollama Mistral (streaming via HTTP)
- Streaming: Token-by-token generation
- Caching: Instant responses for repeated questions

**Voice Output:**
- TTS: pyttsx3 (local, no API)
- Voice: Reed (American male, en-US)
- Speed: 210 WPM (natural conversation)
- Speaking: Sentence-by-sentence as generated

**Avatar Window (PyQt5):**
- Always-on-top window with animated avatar
- Idle state: Static frame (mouth closed)
- Speaking state: 8-frame animation loop (mouth movement)
- Animation FPS: 10 (smooth lip-sync feel)
- Thread-safe signals: start_speaking() / stop_speaking()

### 5. Speed Optimizations
- ✅ Streaming responses (start speaking immediately)
- ✅ Only 2 chunks retrieved (vs 6)
- ✅ Short context chunks (300 chars)
- ✅ Multi-threading (4 CPU threads for Ollama)
- ✅ Response caching (1 hour TTL)
- ✅ Avatar animation runs in background thread

### 6. Conversation Flow
```
User: [Speaks question]
  ↓ (2-5 seconds)
Avatar Window: [Animation starts] 🎭
Avatar: [Starts speaking first sentence]
  ↓ (continues streaming)
Avatar: [Speaks remaining sentences]
Avatar Window: [Returns to idle] 💭
  ↓
User: [Speaks next question]
  ↓ (repeat)
```

## Current Status

✅ **Working:**
- Voice recording (microphone)
- Speech-to-text (Whisper)
- Text-to-speech (Reed voice, natural speed)
- Streaming LLM responses
- Sentence-by-sentence speaking
- Response caching
- **Avatar window with animation (NEW)**

✅ **Optimized:**
- Fast retrieval (2 chunks)
- Streaming for instant response start
- Multi-threading

## Avatar Folder Structure
```
avatar/
  frames/
    1.png    ← Idle frame (mouth closed)
    2.png    ← Talking frame
    3.png    ← Talking frame
    ...
    8.png    ← Talking frame
```

Note: Placeholder frames are auto-generated if none exist.

## Performance Targets
- **Response start:** 2-5 seconds (streaming)
- **Full response:** 10-20 seconds (depending on length)
- **Voice quality:** Male, American accent, natural speed
- **Conversation feel:** Like talking to a person



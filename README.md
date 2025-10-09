# Avatar-Based Conversational Teaching Agent

A real-time AI avatar system that synthesizes personalized teaching agents using voice cloning, face generation, and RAG-powered knowledge retrieval.

## System Architecture

This system integrates multiple AI modules to create a real-time conversational teaching avatar:

- **Voice Cloning**: Clone user's voice from audio samples
- **Avatar Generation**: Create realistic talking head from facial images
- **RAG Engine**: Retrieve relevant teaching content from knowledge base
- **Real-time Processing**: <3s end-to-end latency for live interaction
- **Zoom Integration**: Stream avatar output to video calls

## Tech Stack

- **ASR**: OpenAI Whisper
- **TTS**: Coqui TTS / ElevenLabs
- **Avatar**: SadTalker / Wav2Lip
- **RAG**: LangChain + Chroma
- **LLM**: OpenAI GPT-4
- **Framework**: FastAPI + WebSockets
- **GPU**: CUDA PyTorch

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Setup environment
cp .env.example .env
# Edit .env with your API keys

# Run the system
python main.py
```

## Project Structure

```
zoom-avatar/
├── src/
│   ├── core/           # Core AI modules
│   ├── api/            # FastAPI endpoints
│   ├── utils/          # Utility functions
│   └── config/         # Configuration management
├── models/             # Pre-trained models cache
├── data/              # Training data and knowledge base
├── tests/             # Unit and integration tests
└── docs/              # Documentation
```

## Ethical Considerations

- **Consent**: Explicit user consent for voice/face cloning
- **Watermarking**: Digital signatures in generated content
- **Privacy**: Local processing where possible
- **Transparency**: Clear indication of AI-generated content
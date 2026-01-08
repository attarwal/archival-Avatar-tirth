# Quick Start Guide for Presentation

## For Tomorrow's Presentation

### 1. Install Dependencies

```bash
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Set Up Environment

Create `.env` file (copy from `.env.example`):

```bash
# Required for D-ID video generation
DID_API_KEY=your_did_api_key_here

# D-ID Source URLs (get from D-ID dashboard)
TOCQUEVILLE_SOURCE_URL=https://d-id-public-bucket.s3.amazonaws.com/...
TOCQUEVILLE_VOICE_PRESET=en-US-...

# LLM (local - no API key needed if using Ollama)
LLM_PROVIDER=ollama
OLLAMA_MODEL=llama2

# Or use OpenAI (requires API key)
# LLM_PROVIDER=openai
# OPENAI_API_KEY=your_key_here
```

### 3. Process Texts (Already Done!)

```bash
python -m src.ingest.primary_text_ingest
```

### 4. Embed Texts into Vector DB

```bash
python -m src.ingest.embed_and_upsert
```

### 5. Start Server

```bash
uvicorn src.server.main:app --reload
```

### 6. Test It

**Text Answer:**
```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"query": "What is democracy?", "persona": {"key": "tocqueville"}}'
```

**Video Answer (D-ID):**
```bash
curl -X POST http://localhost:8000/ask/video \
  -H "Content-Type: application/json" \
  -d '{"query": "What is democracy?", "persona_key": "tocqueville"}'
```

### 7. D-ID Setup (Required for Video)

1. Sign up at https://d-id.com
2. Get API key from dashboard
3. Create/upload a source image or video for your avatar
4. Get the source URL from D-ID
5. Add to `.env` file

### 8. Ollama Setup (For Local LLM)

If using Ollama for local LLM:

```bash
# Install Ollama from https://ollama.ai
# Then pull a model:
ollama pull llama2
# Or a smaller/faster model:
ollama pull mistral
```

Update `.env`:
```
OLLAMA_MODEL=mistral  # or llama2
```

## Quick Demo Script

Run the test script:

```bash
python test_demo.py
```

## API Endpoints

- `GET /` - API info
- `GET /personas` - List available personas
- `POST /ask` - Get text answer
- `POST /ask/video` - Get video answer (D-ID)

## Troubleshooting

**"D-ID API key not configured"**
- Add `DID_API_KEY` to `.env`

**"Ollama connection error"**
- Make sure Ollama is running: `ollama serve`
- Or switch to OpenAI in `.env`

**"No module named 'src'"**
- Make sure you're running from project root
- Activate venv: `source venv/bin/activate`

**"Vector DB empty"**
- Run embedding: `python -m src.ingest.embed_and_upsert`





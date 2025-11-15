# Philosophy Education Tool with AI Avatars

A production-grade philosophy education platform featuring two AI philosopher avatars that answer questions using RAG (Retrieval-Augmented Generation) over Wikipedia content, with D-ID integration for talking avatar video generation and Zoom Video SDK support.

## Project Overview

**Pipeline Flow:**
1. Fetch & clean Wikipedia pages for specified philosophers
2. Embed and store chunks in a vector database (ChromaDB)
3. Implement RAG answerer with strict persona layer (stay faithful to the thinker)
4. Build parallel RAG over instructor course materials
5. Send final, pedagogically clear answers to D-ID to generate talking avatar video
6. Wire the stream into Zoom (Video SDK / App)

**Non-negotiables:**
- Don't invent facts; ground answers with retrieved citations (page/section)
- Enforce persona constraints (voice, style, scope)
- Keep the stack simple and local-first where possible
- Output production-grade, readable, typed code with tests
- No student personas; stick to the 2 philosopher avatars specified

---

## ✅ What's Been Completed

### Core Configuration
- **`src/config.py`** ✅
  - Pydantic settings class with environment variable loading
  - Configures embeddings provider (local vs OpenAI)
  - Vector DB path and collection names
  - D-ID API configuration
  - **Status:** Complete and functional

### Utility Functions
- **`src/utils/text.py`** ✅
  - `clean_wiki_text()`: Normalizes whitespace and removes `[citation needed]` markers
  - **Status:** Complete

- **`src/utils/chunk.py`** ✅
  - `semantic_chunks()`: Sentence-window splitter for text chunking (max_tokens=500 default)
  - **Status:** Complete

### Data Ingestion
- **`src/ingest/wikipedia_fetch.py`** ✅
  - Loads raw Wikipedia text files from `data/raw/wiki/`
  - Cleans text using `clean_wiki_text()`
  - Saves processed text to `data/processed/`
  - Main function processes Kant and Arendt by default
  - **Status:** Complete (but see import path issue below)

- **`src/ingest/embed_and_upsert.py`** ✅
  - `get_embedder()`: Supports both local (sentence-transformers) and OpenAI embeddings
  - `get_collection()`: ChromaDB collection management
  - `upsert_folder_to_coll()`: Chunks, embeds, and upserts documents to vector DB
  - **Status:** Complete (but see import path issue below)

### RAG System
- **`src/rag/retriever.py`** ✅
  - `get_collection()`: ChromaDB collection access
  - `retrieve()`: Semantic search returning (document, metadata, distance) tuples
  - **Status:** Complete

- **`src/rag/prompts.py`** ✅
  - `AVATAR_SYSTEM_TEMPLATE`: Strict persona template with citation requirements
  - `INSTRUCTOR_SYSTEM_TEMPLATE`: Course materials template
  - `ANSWER_FORMAT`: Structured answer format with citations
  - **Status:** Complete

- **`src/rag/answerer.py`** ⚠️ **PARTIALLY COMPLETE**
  - `synthesize_answer()`: Retrieves chunks, formats prompts, synthesizes answers
  - **Current Limitation:** Uses naive extractive synthesis (first 1200 chars) instead of LLM
  - **Status:** Structure complete, but needs LLM integration

### API Server
- **`src/server/main.py`** ⚠️ **PARTIALLY COMPLETE**
  - FastAPI app with `/ask` endpoint
  - Accepts query, mode (avatar/instructor), and persona
  - **Current Limitation:** Returns text only; D-ID integration not wired in
  - **Status:** Basic endpoint works, but missing D-ID video generation endpoint

- **`src/server/deps.py`** ✅
  - `did_create_talk()`: Creates D-ID talking avatar job
  - `did_wait_result()`: Polls D-ID API for completion
  - **Status:** Complete (but not yet integrated into API)

---

## ❌ What Needs to Be Done

### 🔴 Critical (Blocking Functionality)

#### 1. **Fix Import Path Inconsistencies**
**Issue:** Mixed import styles across files
- `wikipedia_fetch.py` uses: `from utils.text import clean_wiki_text`
- `embed_and_upsert.py` uses: `from utils.chunk import semantic_chunks` AND `from src.config import settings`
- Should standardize to: `from src.utils.text import clean_wiki_text`

**Files to fix:**
- `src/ingest/wikipedia_fetch.py` (line 2)
- `src/ingest/embed_and_upsert.py` (line 5)

#### 2. **Integrate LLM into Answer Generation**
**Current State:** `answerer.py` uses extractive synthesis (first 1200 chars of context)
**Needed:** Replace with actual LLM call (OpenAI, Anthropic, or local model)

**Location:** `src/rag/answerer.py` line 21
```python
# Current (naive):
answer = context[:1200]

# Needed:
# Call LLM with system prompt + context + user query
# Use OpenAI API, Anthropic, or local model (Ollama, etc.)
```

**Requirements:**
- Accept LLM provider via config (OpenAI, Anthropic, local)
- Format prompt: system + context + user query
- Generate answer that stays within persona constraints
- Preserve citation information

#### 3. **Wire D-ID into API Endpoint**
**Current State:** D-ID functions exist but aren't called from API
**Needed:** Create new endpoint `/ask/video` that:
1. Calls `/ask` to get answer text
2. Extracts answer text (remove citations for D-ID)
3. Calls `did_create_talk()` with answer text
4. Polls with `did_wait_result()`
5. Returns video URL or streams video

**Location:** `src/server/main.py`
**Dependencies:** Need to configure:
- D-ID API key in `.env`
- Source image/video URL for avatar face
- Voice preset per philosopher

#### 4. **Create Project Infrastructure Files**
**Missing Files:**
- `requirements.txt` - Python dependencies
- `.env.example` - Environment variable template
- Directory structure (`data/`, `vectordb/`, etc.)

**Dependencies needed:**
```
fastapi
uvicorn
pydantic
chromadb
sentence-transformers
openai (optional)
requests
python-dotenv (for .env loading)
```

### 🟡 Important (Enhancements)

#### 5. **Missing Utility Files**
**From original spec:**
- `src/utils/io.py` - File I/O helpers
- `src/utils/citations.py` - Citation formatting utilities
- `src/ingest/instructor_ingest.py` - Instructor material processing

#### 6. **Persona Management**
**Current State:** Persona hardcoded in `main.py` (Kant only)
**Needed:**
- Define persona configs for both philosophers (Kant, Arendt)
- Add persona selection to API
- Store persona metadata (voice preset, source image URL, core philosophy)

**Suggested structure:**
```python
PERSONAS = {
    "kant": {
        "name": "Immanuel Kant",
        "core": "deontological ethics and transcendental idealism",
        "voice_preset": "en-US-...",
        "source_url": "https://...",
    },
    "arendt": {
        "name": "Hannah Arendt",
        "core": "political theory and the nature of totalitarianism",
        "voice_preset": "en-US-...",
        "source_url": "https://...",
    }
}
```

#### 7. **Create Directory Structure**
**Needed directories:**
```
data/
  raw/
    wiki/
    instructor/
  processed/
  processed_instructor/
vectordb/
src/
  outputs/
    did_jobs/
tests/
```

### 🟢 Nice to Have (Testing & Polish)

#### 8. **Tests**
**From original spec:**
- `tests/test_chunk.py` - Test chunking logic
- `tests/test_retriever.py` - Test retrieval functionality
- Additional tests for answerer, prompts, etc.

#### 9. **Error Handling & Validation**
- Validate persona dict structure
- Handle empty retrieval results
- D-ID API error handling
- Vector DB connection errors

#### 10. **Documentation & Examples**
- API endpoint documentation
- Example `.env` file
- Usage examples
- Setup instructions

#### 11. **Zoom Video SDK Integration** (Future)
- Client-side integration to display D-ID video stream
- Zoom Video SDK setup
- Stream routing

---

## Current Architecture

```
┌─────────────────┐
│  Wikipedia Data │
│  (data/raw/wiki)│
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ wikipedia_fetch │  Clean & process
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ embed_and_upsert│  Chunk → Embed → ChromaDB
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│   ChromaDB      │  Vector store (avatars, instructor)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  RAG Retriever  │  Semantic search
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│   Answerer      │  ⚠️ Currently extractive (needs LLM)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  FastAPI /ask   │  Returns text answer
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  D-ID API       │  ⚠️ Functions exist but not wired
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  Video URL      │  Talking avatar video
└─────────────────┘
```

---

## Next Steps (Recommended Order)

1. **Fix import paths** (5 min) - Standardize all imports to `src.*`
2. **Create `requirements.txt` and `.env.example`** (10 min) - Get project runnable
3. **Create directory structure** (5 min) - Set up data folders
4. **Integrate LLM into `answerer.py`** (30-60 min) - Core functionality
5. **Wire D-ID into API** (30 min) - Add `/ask/video` endpoint
6. **Add persona management** (20 min) - Support both philosophers
7. **Add missing utility files** (30 min) - Complete the spec
8. **Add basic tests** (1 hour) - Ensure quality
9. **Error handling & validation** (30 min) - Production readiness

---

## Current Limitations

1. **No LLM Integration:** Answers are extractive (first 1200 chars), not generated
2. **D-ID Not Wired:** Functions exist but API doesn't call them
3. **Single Persona:** Only Kant hardcoded, no Arendt support
4. **No Tests:** No test coverage yet
5. **Import Inconsistencies:** Mixed import styles will break at runtime
6. **Missing Infrastructure:** No `requirements.txt`, `.env.example`, or directory structure
7. **No Error Handling:** Minimal validation and error handling

---

## File Status Summary

| File | Status | Notes |
|------|--------|-------|
| `src/config.py` | ✅ Complete | |
| `src/utils/text.py` | ✅ Complete | |
| `src/utils/chunk.py` | ✅ Complete | |
| `src/utils/io.py` | ❌ Missing | From spec |
| `src/utils/citations.py` | ❌ Missing | From spec |
| `src/ingest/wikipedia_fetch.py` | ⚠️ Needs import fix | |
| `src/ingest/instructor_ingest.py` | ❌ Missing | From spec |
| `src/ingest/embed_and_upsert.py` | ⚠️ Needs import fix | |
| `src/rag/retriever.py` | ✅ Complete | |
| `src/rag/prompts.py` | ✅ Complete | |
| `src/rag/answerer.py` | ⚠️ Needs LLM | Currently extractive |
| `src/server/main.py` | ⚠️ Needs D-ID endpoint | Basic endpoint only |
| `src/server/deps.py` | ✅ Complete | Not integrated yet |
| `requirements.txt` | ❌ Missing | |
| `.env.example` | ❌ Missing | |
| `README.md` | ✅ Complete | This file |
| `tests/` | ❌ Missing | No tests yet |

---

## Getting Started (Once Critical Issues Fixed)

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set up environment:**
   ```bash
   cp .env.example .env
   # Edit .env with your API keys
   ```

3. **Add Wikipedia data:**
   ```bash
   # Place raw Wikipedia text files in data/raw/wiki/
   # e.g., Immanuel_Kant.txt, Hannah_Arendt.txt
   ```

4. **Process and embed:**
   ```bash
   python -m src.ingest.wikipedia_fetch
   python -m src.ingest.embed_and_upsert
   ```

5. **Run server:**
   ```bash
   uvicorn src.server.main:app --reload
   ```

6. **Test API:**
   ```bash
   curl -X POST http://localhost:8000/ask \
     -H "Content-Type: application/json" \
     -d '{"query": "What is the categorical imperative?", "mode": "avatar"}'
   ```

---

## Notes

- **Model Used:** This documentation was generated using an AI assistant
- **Stack:** Python 3.11, FastAPI, ChromaDB, sentence-transformers, D-ID API
- **Philosophy:** Local-first, simple dependencies, production-grade code


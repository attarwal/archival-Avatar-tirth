# Conversational AI Avatars for Political Science Education

A production-grade conversational AI avatar platform for political science education featuring **Alexis de Tocqueville** and **Max Weber** avatars that answer questions using RAG (Retrieval-Augmented Generation) over primary texts, with support for both individual private tutoring and collective classroom observation modes via Zoom.

## Project Overview

Based on the thesis proposal, this project is a **conversational AI avatar platform for political science education** featuring:
- **Two specific avatars**: Alexis de Tocqueville and Max Weber (grounded in primary texts)
- **Dual operational modes**: Individual (private) vs Collective (classroom observation)
- **Multi-avatar debate**: Avatars can debate each other on student-posed topics
- **RAG with hybrid search**: BM25 + SBERT + cross-encoder reranking
- **Full pipeline**: ASR → RAG → LLM → Faithfulness Check → TTS → Avatar Video → Zoom

**Pipeline Flow:**
1. Process primary texts (Tocqueville's "Democracy in America", Weber's "Economy and Society" and "The Protestant Ethic")
2. Embed and store chunks in a vector database with hybrid search (BM25 + SBERT)
3. Implement RAG answerer with strict persona layer (stay faithful to the thinker)
4. Build parallel RAG over instructor course materials
5. Support multi-avatar debates between Tocqueville and Weber
6. Send final, pedagogically clear answers to D-ID to generate talking avatar video
7. Wire the stream into Zoom (Video SDK / App) with dual mode support

**Non-negotiables:**
- Don't invent facts; ground answers with retrieved citations (page/section)
- Enforce persona constraints (voice, style, scope)
- Verify faithfulness to source texts (>90% accuracy target)
- Support both Individual and Collective modes
- Keep the stack simple and local-first where possible
- Output production-grade, readable, typed code with tests

---

## System Architecture (From Thesis)

```
[Zoom Audio Input]
    |
    v
[Voice Activity Detection + ASR]
    |
    v
[Dialogue Manager] -----> [Mode Controller]
    |                      (Individual/Collective)
    v
[RAG Pipeline]
- Retrieval (BM25 + SBERT)
- Reranking (Cross-Encoder)
- Generation (LLM + Citations)
    |
    v
[Faithfulness Check]
    |
    v
[TTS Synthesis] --> [Avatar Video Renderer] --> [Zoom Output]
```

---

## Key Differences from Initial Spec

### 1. **Specific Philosophers (Not Generic)**
- ❌ **Initial**: Generic "philosophers" (Kant, Arendt mentioned)
- ✅ **Thesis**: **Tocqueville** and **Weber** specifically
- **Impact**: Need to update persona definitions, source texts, and knowledge base

### 2. **Source Materials**
- ❌ **Initial**: Wikipedia pages
- ✅ **Thesis**: **Primary texts**:
  - Tocqueville: "Democracy in America"
  - Weber: "Economy and Society", "The Protestant Ethic"
- **Impact**: Need to update ingestion pipeline for primary texts (not Wikipedia)

### 3. **RAG Architecture**
- ❌ **Initial**: Simple semantic search (ChromaDB with sentence-transformers)
- ✅ **Thesis**: **Hybrid search**:
  - BM25 (sparse/lexical)
  - SBERT (dense/semantic)
  - Cross-encoder reranking
- **Impact**: Need to implement hybrid retrieval, not just ChromaDB

### 4. **Multi-Avatar Debate Feature**
- ❌ **Initial**: Not mentioned
- ✅ **Thesis**: **Core feature** - students can request debates between Tocqueville and Weber
- **Impact**: Need to implement debate orchestration system

### 5. **Dual Operational Modes**
- ❌ **Initial**: Single mode assumed
- ✅ **Thesis**: **Two distinct modes**:
  - **Individual Mode**: Private one-on-one, personalized follow-up
  - **Collective Mode**: Class observes, multi-speaker turn-taking, peer acknowledgment
- **Impact**: Need mode controller and different conversation management

### 6. **Full Audio/Video Pipeline**
- ❌ **Initial**: Text → D-ID (assumed)
- ✅ **Thesis**: **Complete pipeline**:
  - Zoom audio input → ASR (Automatic Speech Recognition)
  - Voice Activity Detection
  - Dialogue Manager with Mode Controller
  - RAG Pipeline
  - Faithfulness Check
  - TTS Synthesis → Avatar Video Renderer → Zoom Output
- **Impact**: Need ASR integration, TTS, and Zoom SDK (not just D-ID)

### 7. **Faithfulness Verification**
- ❌ **Initial**: Mentioned but not detailed
- ✅ **Thesis**: **Explicit requirement** - verify responses are grounded, abstain when insufficient evidence
- **Impact**: Need faithfulness checking module

### 8. **Guardrails**
- ❌ **Initial**: Basic persona constraints
- ✅ **Thesis**: **Explicit guardrails**:
  - Abstention when evidence insufficient
  - Prevent disclosure of assignment solutions
  - Verify faithfulness to reject unsupported claims
- **Impact**: Need guardrail system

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
  - **Status:** Complete (needs update for primary texts)

- **`src/utils/chunk.py`** ✅
  - `semantic_chunks()`: Sentence-window splitter for text chunking (max_tokens=500 default)
  - **Status:** Complete

### Data Ingestion
- **`src/ingest/wikipedia_fetch.py`** ⚠️
  - Loads raw text files from `data/raw/wiki/`
  - Cleans text using `clean_wiki_text()`
  - Saves processed text to `data/processed/`
  - **Status:** Complete but needs update for primary texts (Tocqueville, Weber)
  - **Note:** Should be renamed/updated to `primary_text_ingest.py`

- **`src/ingest/embed_and_upsert.py`** ⚠️
  - `get_embedder()`: Supports both local (sentence-transformers) and OpenAI embeddings
  - `get_collection()`: ChromaDB collection management
  - `upsert_folder_to_coll()`: Chunks, embeds, and upserts documents to vector DB
  - **Status:** Complete but needs hybrid search (BM25 + SBERT + reranking)

### RAG System
- **`src/rag/retriever.py`** ⚠️
  - `get_collection()`: ChromaDB collection access
  - `retrieve()`: Semantic search returning (document, metadata, distance) tuples
  - **Status:** Complete but needs hybrid retrieval (BM25 + SBERT + cross-encoder)

- **`src/rag/prompts.py`** ⚠️
  - `AVATAR_SYSTEM_TEMPLATE`: Strict persona template with citation requirements
  - `INSTRUCTOR_SYSTEM_TEMPLATE`: Course materials template
  - `ANSWER_FORMAT`: Structured answer format with citations
  - **Status:** Complete but needs specific personas for Tocqueville and Weber

- **`src/rag/answerer.py`** ⚠️ **PARTIALLY COMPLETE**
  - `synthesize_answer()`: Retrieves chunks, formats prompts, synthesizes answers
  - **Current Limitation:** Uses naive extractive synthesis (first 1200 chars) instead of LLM
  - **Status:** Structure complete, but needs LLM integration

### API Server
- **`src/server/main.py`** ⚠️ **PARTIALLY COMPLETE**
  - FastAPI app with `/ask` endpoint
  - Accepts query, mode (avatar/instructor), and persona
  - **Current Limitation:** Returns text only; D-ID integration not wired in; no mode controller
  - **Status:** Basic endpoint works, but missing D-ID video generation endpoint and mode support

- **`src/server/deps.py`** ✅
  - `did_create_talk()`: Creates D-ID talking avatar job
  - `did_wait_result()`: Polls D-ID API for completion
  - **Status:** Complete (but not yet integrated into API)

---

## ❌ What Needs to Be Done

### 🔴 Critical Missing Features

#### 1. **ASR (Automatic Speech Recognition)**
- **Status**: ❌ Not implemented
- **Need**: Zoom audio → text transcription
- **Options**: Whisper (OpenAI), AssemblyAI, Google Speech-to-Text
- **Location**: Need `src/asr/transcriber.py`

#### 2. **Hybrid Retrieval System**
- **Status**: ⚠️ Only semantic search (ChromaDB) exists
- **Need**: 
  - BM25 implementation (sparse/lexical search)
  - SBERT embeddings (dense search)
  - Cross-encoder reranking
  - Combine results from both approaches
- **Location**: Update `src/rag/retriever.py`, add `src/rag/reranker.py`

#### 3. **Multi-Avatar Debate Orchestration**
- **Status**: ❌ Not implemented
- **Need**: 
  - Turn-based dialogue between avatars
  - Topic-grounded retrieval from respective primary texts
  - Debate request handling from students
- **Location**: Need `src/dialogue/debate_orchestrator.py`

#### 4. **Mode Controller**
- **Status**: ❌ Not implemented
- **Need**:
  - Individual Mode: Single-student tracking, personalized follow-up
  - Collective Mode: Multi-speaker turn-taking, peer acknowledgment, name recognition
- **Location**: Need `src/dialogue/mode_controller.py`

#### 5. **Dialogue Manager**
- **Status**: ❌ Not implemented
- **Need**: Conversation history, context management, turn-taking logic
- **Location**: Need `src/dialogue/manager.py`

#### 6. **Faithfulness Verification**
- **Status**: ❌ Not implemented
- **Need**: 
  - Verify citations support claims
  - Abstention logic when evidence insufficient
  - Target: >90% accuracy
- **Location**: Need `src/rag/faithfulness.py`

#### 7. **TTS (Text-to-Speech)**
- **Status**: ⚠️ D-ID handles this, but need integration
- **Need**: TTS synthesis before avatar rendering
- **Location**: Need `src/tts/synthesizer.py` (or integrate D-ID properly)

#### 8. **Zoom SDK Integration**
- **Status**: ❌ Not implemented
- **Need**: 
  - Audio capture from Zoom
  - Virtual camera for avatar video output
  - Stream management
- **Location**: Need `src/zoom/audio_capture.py`, `src/zoom/video_stream.py`

### 🟡 Important Enhancements

#### 9. **Fix Import Path Inconsistencies**
**Issue:** Mixed import styles across files
- `wikipedia_fetch.py` uses: `from utils.text import clean_wiki_text`
- `embed_and_upsert.py` uses: `from utils.chunk import semantic_chunks` AND `from src.config import settings`
- Should standardize to: `from src.utils.text import clean_wiki_text`

**Files to fix:**
- `src/ingest/wikipedia_fetch.py` (line 2)
- `src/ingest/embed_and_upsert.py` (line 5)

#### 10. **Integrate LLM into Answer Generation**
**Current State:** `answerer.py` uses extractive synthesis (first 1200 chars of context)
**Needed:** Replace with actual LLM call (OpenAI, Anthropic, or local model)

**Location:** `src/rag/answerer.py` line 21
**Requirements:**
- Accept LLM provider via config (OpenAI, Anthropic, local)
- Format prompt: system + context + user query
- Generate answer that stays within persona constraints
- Preserve citation information

#### 11. **Wire D-ID into API Endpoint**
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

#### 12. **Primary Text Ingestion**
- **Status**: ⚠️ Currently set up for Wikipedia
- **Need**: Update for Tocqueville and Weber primary texts
- **Files**: Update `wikipedia_fetch.py` → `primary_text_ingest.py`

#### 13. **Persona Definitions**
- **Status**: ⚠️ Generic templates exist
- **Need**: Specific prompts for:
  - **Tocqueville**: Observational, comparative, 19th century democratic theory
  - **Weber**: Analytical, typological, early 20th century sociology

#### 14. **Guardrail System**
- **Status**: ❌ Not implemented
- **Need**:
  - Assignment solution firewall
  - Evidence sufficiency checks
  - Unsupported claim rejection
- **Location**: Need `src/guardrails/validator.py`

#### 15. **Citation System**
- **Status**: ⚠️ Basic citation format exists
- **Need**: Proper citation metadata (page numbers, sections) from primary texts

#### 16. **Missing Utility Files**
**From original spec:**
- `src/utils/io.py` - File I/O helpers
- `src/utils/citations.py` - Citation formatting utilities
- `src/ingest/instructor_ingest.py` - Instructor material processing

#### 17. **Create Project Infrastructure Files**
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
rank-bm25 (for BM25 search)
transformers (for cross-encoder reranking)
```

### 🟢 Nice to Have (Testing & Polish)

#### 18. **Tests**
**From original spec:**
- `tests/test_chunk.py` - Test chunking logic
- `tests/test_retriever.py` - Test retrieval functionality
- `tests/test_faithfulness.py` - Test faithfulness verification
- Additional tests for answerer, prompts, etc.

#### 19. **Error Handling & Validation**
- Validate persona dict structure
- Handle empty retrieval results
- D-ID API error handling
- Vector DB connection errors

#### 20. **Documentation & Examples**
- API endpoint documentation
- Example `.env` file
- Usage examples
- Setup instructions

---

## Updated File Structure Needed

```
philo-avatars/
├── .env.example
├── README.md
├── requirements.txt
├── data/
│   ├── raw/
│   │   ├── tocqueville/          # Primary texts
│   │   │   └── democracy_in_america.txt
│   │   └── weber/
│   │       ├── economy_and_society.txt
│   │       └── protestant_ethic.txt
│   ├── processed/
│   └── processed_instructor/
├── vectordb/
├── src/
│   ├── config.py                 ✅
│   ├── utils/
│   │   ├── text.py               ✅
│   │   ├── chunk.py              ✅
│   │   ├── io.py                 ❌ Missing
│   │   └── citations.py          ❌ Missing
│   ├── ingest/
│   │   ├── primary_text_ingest.py    ❌ Need (replace wikipedia_fetch.py)
│   │   ├── instructor_ingest.py      ❌ Missing
│   │   └── embed_and_upsert.py       ⚠️ Needs hybrid search
│   ├── asr/
│   │   └── transcriber.py            ❌ Missing (ASR integration)
│   ├── rag/
│   │   ├── retriever.py             ⚠️ Needs hybrid search
│   │   ├── reranker.py               ❌ Missing (cross-encoder)
│   │   ├── prompts.py                ⚠️ Needs specific personas
│   │   ├── answerer.py               ⚠️ Needs LLM integration
│   │   └── faithfulness.py            ❌ Missing
│   ├── dialogue/
│   │   ├── manager.py                ❌ Missing
│   │   ├── mode_controller.py       ❌ Missing
│   │   └── debate_orchestrator.py    ❌ Missing
│   ├── guardrails/
│   │   └── validator.py              ❌ Missing
│   ├── tts/
│   │   └── synthesizer.py           ❌ Missing (or use D-ID)
│   ├── server/
│   │   ├── main.py                  ⚠️ Needs mode support
│   │   └── deps.py                  ✅
│   └── zoom/
│       ├── audio_capture.py          ❌ Missing
│       └── video_stream.py           ❌ Missing
└── tests/
    ├── test_chunk.py                 ❌ Missing
    ├── test_retriever.py             ❌ Missing
    └── test_faithfulness.py          ❌ Missing
```

---

## Implementation Priority (Based on Thesis Timeline)

### Phase 1: Platform Development (Jan-Feb 2026)
1. ✅ Basic RAG pipeline (partially done)
2. ❌ ASR pipeline for Zoom audio
3. ❌ Hybrid retrieval (BM25 + SBERT + reranking)
4. ⚠️ LLM integration (needs completion)
5. ❌ Primary text ingestion (Tocqueville, Weber)
6. ⚠️ Persona design (needs specific prompts)
7. ❌ Multi-avatar debate orchestration

### Phase 2: Integration & Testing (Feb-Mar 2026)
1. ❌ Zoom SDK integration
2. ❌ Mode development (Individual/Collective)
3. ❌ Guardrails implementation
4. ❌ End-to-end testing

### Phase 3: Technical Evaluation (Mar 2026)
1. ❌ Faithfulness assessment
2. ❌ Citation verification
3. ❌ Expert review preparation

---

## Key Research Questions to Support

### RQ1: Platform Development
- Can platform reliably support both individual and collective modes?
- Do avatar responses accurately represent Tocqueville's and Weber's positions?
- **Success Criteria**: Natural conversational flow, expert-verified accuracy

### RQ2: Question-Asking Patterns
- How does social configuration affect question types?
- **Individual Mode**: More foundational questions? Less evaluation anxiety?
- **Collective Mode**: More peer-referenced questions? Vicarious learning?
- **Data**: Code questions by cognitive level (foundational, exploratory, synthesis)

---

## Next Steps (Recommended Order)

1. **Fix import paths** (5 min) - Standardize all imports to `src.*`
2. **Create `requirements.txt` and `.env.example`** (10 min) - Get project runnable
3. **Create directory structure** (5 min) - Set up data folders
4. **Update persona definitions** (20 min) - Tocqueville and Weber specific
5. **Update primary text ingestion** (30 min) - Replace Wikipedia with primary texts
6. **Integrate LLM into `answerer.py`** (30-60 min) - Core functionality
7. **Implement hybrid retrieval** (2-3 hours) - BM25 + SBERT + reranking
8. **Wire D-ID into API** (30 min) - Add `/ask/video` endpoint
9. **Add mode controller** (1-2 hours) - Individual/Collective modes
10. **Implement debate orchestration** (2-3 hours) - Multi-avatar debates
11. **Add ASR integration** (1-2 hours) - Zoom audio → text
12. **Implement faithfulness verification** (2-3 hours) - Grounding checks
13. **Add guardrails** (1-2 hours) - Assignment firewall, evidence checks
14. **Zoom SDK integration** (3-4 hours) - Audio capture, video streaming

---

## Current Limitations

1. **No LLM Integration:** Answers are extractive (first 1200 chars), not generated
2. **D-ID Not Wired:** Functions exist but API doesn't call them
3. **No Hybrid Retrieval:** Only semantic search, missing BM25 and reranking
4. **No ASR:** No audio input processing
5. **No Mode Support:** Single mode only, no Individual/Collective distinction
6. **No Debate System:** Multi-avatar debates not implemented
7. **No Faithfulness Checks:** No verification of grounding
8. **No Guardrails:** Missing assignment firewall and evidence checks
9. **Generic Personas:** Not specific to Tocqueville and Weber
10. **Wikipedia-based:** Needs update for primary texts
11. **Import Inconsistencies:** Mixed import styles will break at runtime
12. **Missing Infrastructure:** No `requirements.txt`, `.env.example`, or directory structure
13. **No Tests:** No test coverage yet
14. **No Zoom SDK:** No audio/video integration

---

## File Status Summary

| File | Status | Notes |
|------|--------|-------|
| `src/config.py` | ✅ Complete | |
| `src/utils/text.py` | ✅ Complete | Needs update for primary texts |
| `src/utils/chunk.py` | ✅ Complete | |
| `src/utils/io.py` | ❌ Missing | From spec |
| `src/utils/citations.py` | ❌ Missing | From spec |
| `src/ingest/wikipedia_fetch.py` | ⚠️ Needs update | Should be primary_text_ingest.py |
| `src/ingest/instructor_ingest.py` | ❌ Missing | From spec |
| `src/ingest/embed_and_upsert.py` | ⚠️ Needs hybrid search | |
| `src/asr/transcriber.py` | ❌ Missing | Critical |
| `src/rag/retriever.py` | ⚠️ Needs hybrid search | |
| `src/rag/reranker.py` | ❌ Missing | Critical |
| `src/rag/prompts.py` | ⚠️ Needs specific personas | |
| `src/rag/answerer.py` | ⚠️ Needs LLM | Currently extractive |
| `src/rag/faithfulness.py` | ❌ Missing | Critical |
| `src/dialogue/manager.py` | ❌ Missing | Critical |
| `src/dialogue/mode_controller.py` | ❌ Missing | Critical |
| `src/dialogue/debate_orchestrator.py` | ❌ Missing | Critical |
| `src/guardrails/validator.py` | ❌ Missing | Important |
| `src/tts/synthesizer.py` | ❌ Missing | Or use D-ID |
| `src/server/main.py` | ⚠️ Needs mode support | Basic endpoint only |
| `src/server/deps.py` | ✅ Complete | Not integrated yet |
| `src/zoom/audio_capture.py` | ❌ Missing | Critical |
| `src/zoom/video_stream.py` | ❌ Missing | Critical |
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

3. **Add primary text data:**
   ```bash
   # Place primary texts in data/raw/tocqueville/ and data/raw/weber/
   # e.g., democracy_in_america.txt, economy_and_society.txt
   ```

4. **Process and embed:**
   ```bash
   python -m src.ingest.primary_text_ingest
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
     -d '{"query": "What is democracy?", "mode": "avatar", "persona": {"name": "Alexis de Tocqueville", "core": "democratic theory"}}'
   ```

---

## Quick Start

### Installation

```bash
# Activate virtual environment
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install optional dependencies for better performance
pip install faster-whisper silero-vad piper-tts
```

### Setup

1. **Create `.env` file:**
```bash
# LLM (local - no API key needed if using Ollama)
LLM_PROVIDER=ollama
OLLAMA_MODEL=mistral

# D-ID (optional - for video generation)
DID_API_KEY=your_did_api_key_here
TOCQUEVILLE_SOURCE_URL=https://d-id-public-bucket.s3.amazonaws.com/...
TOCQUEVILLE_VOICE_PRESET=en-US-Adam
```

2. **Process texts and embed:**
```bash
python -m src.ingest.primary_text_ingest
python -m src.ingest.embed_and_upsert
```

3. **Start server:**
```bash
./run.sh server  # Or: uvicorn src.server.main:app --reload
```

4. **Start voice conversation:**
```bash
./run.sh voice  # Or: python -m src.voice_interaction
```

### Voice Conversation

- Speak naturally into microphone
- Avatar responds with voice and animation
- Say "Hey Alexis" or "Hey Kant" to activate specific avatar
- Say "quit" or "goodbye" to exit

### Meeting Platform Integration

**Prerequisites:**
- OBS Studio: https://obsproject.com/
- BlackHole (virtual audio): https://github.com/ExistentialAudio/BlackHole

**Steps:**
1. Install OBS and BlackHole
2. Run: `./run.sh meeting`
3. In OBS: Add "Window Capture" → Select avatar window → Start Virtual Camera
4. Join meeting → Select "OBS Virtual Camera" as camera → Select "BlackHole 2ch" as microphone
5. Say "Hey Alexis" or "Hey Kant" to activate avatar

**Multiple Avatars:**
- Add multiple "Window Capture" sources in OBS (one per avatar)
- Arrange side-by-side in OBS canvas
- All avatars appear in one camera feed
- Each responds to its own wake word

**Zoom SDK Integration (Separate Participants):**
- Each avatar joins as independent participant
- Requires Zoom SDK credentials (optional - can use virtual camera method)
- Usage: `./run.sh zoom-meeting <meeting-id> [password]`
- Add to `.env` if using SDK:
  - `ZOOM_ACCOUNT_ID=...`
  - `ZOOM_CLIENT_ID=...`
  - `ZOOM_CLIENT_SECRET=...`

**Google Meet Integration:**
- Virtual camera method works immediately
- Usage: `./run.sh google-meet <meeting-code>`
- Media API requires Google Workspace credentials (optional)

---

## D-ID Setup (Optional - for Video Generation)

1. Sign up at https://d-id.com
2. Get API key from dashboard
3. Create/upload source image or video for avatar
4. Get source URL from D-ID dashboard
5. Add to `.env`:
```bash
DID_API_KEY=your_api_key_here
TOCQUEVILLE_SOURCE_URL=https://d-id-public-bucket.s3.amazonaws.com/...
TOCQUEVILLE_VOICE_PRESET=en-US-Adam
```

Test video generation:
```bash
curl -X POST http://localhost:8000/ask/video \
  -H "Content-Type: application/json" \
  -d '{"query": "What is democracy?", "persona_key": "tocqueville"}'
```

## API Endpoints

- `GET /` - API info
- `GET /personas` - List available personas
- `POST /ask` - Get text answer
- `POST /ask/video` - Get video answer (D-ID)

## Troubleshooting

**"Server is NOT running!"**
- Start server: `./run.sh server` or `uvicorn src.server.main:app --reload`

**"Ollama connection error"**
- Start Ollama: `ollama serve`
- Or switch to OpenAI in `.env`

**"No speech detected"**
- Check microphone permissions
- Speak louder or closer to mic

**"Vector DB empty"**
- Run: `python -m src.ingest.embed_and_upsert`

**"D-ID API key not configured"**
- Add `DID_API_KEY` to `.env` (optional, only needed for video)

## Notes

- **Thesis Timeline:** 6 months (Nov 2025 - May 2026)
- **Stack:** Python 3.11, FastAPI, ChromaDB, sentence-transformers, D-ID API, Zoom SDK
- **Philosophy:** Local-first, simple dependencies, production-grade code

---

## Implementation Plan

### Phase 0: Foundation & Quick Wins (Week 1)
**Goal:** Get project runnable and fix immediate blockers

#### Task 0.1: Fix Import Path Inconsistencies ⚡ **URGENT**
- **Time:** 10 minutes
- **Files:** 
  - `src/ingest/wikipedia_fetch.py` (line 2)
  - `src/ingest/embed_and_upsert.py` (line 5)
- **Action:** Standardize all imports to `from src.utils.*` format
- **Dependencies:** None
- **Priority:** 🔴 Critical (blocks everything else)

#### Task 0.2: Create Project Infrastructure
- **Time:** 30 minutes
- **Files to create:**
  - `requirements.txt` - All Python dependencies
  - `.env.example` - Environment variable template
  - Directory structure (`data/`, `vectordb/`, `tests/`, etc.)
- **Dependencies:** None
- **Priority:** 🔴 Critical (needed for setup)

#### Task 0.3: Create Missing Utility Files
- **Time:** 45 minutes
- **Files to create:**
  - `src/utils/io.py` - File I/O helpers (read/write with encoding, path management)
  - `src/utils/citations.py` - Citation formatting utilities (format citations, extract metadata)
- **Dependencies:** None
- **Priority:** 🟡 Important (needed for later tasks)

---

### Phase 1: Core RAG Enhancement (Week 1-2)
**Goal:** Make RAG system production-ready with LLM integration

#### Task 1.1: Update Persona Definitions
- **Time:** 1 hour
- **File:** `src/rag/prompts.py`
- **Action:** 
  - Create specific prompts for Tocqueville (observational, comparative, 19th century democratic theory)
  - Create specific prompts for Weber (analytical, typological, early 20th century sociology)
  - Add persona constants dictionary
- **Dependencies:** None
- **Priority:** 🟡 Important (needed for accurate responses)

#### Task 1.2: Update Primary Text Ingestion
- **Time:** 1.5 hours
- **Files:** 
  - Rename `wikipedia_fetch.py` → `primary_text_ingest.py`
  - Update to handle Tocqueville and Weber primary texts
  - Add support for page/section metadata extraction
- **Dependencies:** Task 0.1 (import fixes)
- **Priority:** 🟡 Important (needed for correct data)

#### Task 1.3: Integrate LLM into Answer Generation
- **Time:** 2-3 hours
- **File:** `src/rag/answerer.py`
- **Action:**
  - Add LLM provider config (OpenAI, Anthropic, local/Ollama)
  - Replace extractive synthesis with LLM call
  - Format prompt: system + context + user query
  - Preserve citations in response
  - Add error handling for LLM failures
- **Dependencies:** Task 1.1 (personas), Task 0.2 (config)
- **Priority:** 🔴 Critical (core functionality)

#### Task 1.4: Implement Hybrid Retrieval (BM25 + SBERT)
- **Time:** 3-4 hours
- **Files:**
  - Update `src/rag/retriever.py` - Add BM25 sparse search
  - Create `src/rag/reranker.py` - Cross-encoder reranking
  - Update `src/ingest/embed_and_upsert.py` - Store both dense and sparse indices
- **Action:**
  - Implement BM25 indexing (rank-bm25 library)
  - Combine BM25 and SBERT results
  - Add cross-encoder reranking (transformers library)
  - Weight and merge results
- **Dependencies:** Task 0.2 (requirements.txt)
- **Priority:** 🔴 Critical (thesis requirement)

---

### Phase 2: Faithfulness & Guardrails (Week 2-3)
**Goal:** Ensure responses are grounded and safe

#### Task 2.1: Implement Faithfulness Verification
- **Time:** 3-4 hours
- **File:** `src/rag/faithfulness.py`
- **Action:**
  - Verify citations support claims (semantic similarity check)
  - Implement abstention logic when evidence insufficient
  - Add confidence scoring
  - Target: >90% accuracy
- **Dependencies:** Task 1.3 (LLM integration)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 2.2: Implement Guardrail System
- **Time:** 2-3 hours
- **File:** `src/guardrails/validator.py`
- **Action:**
  - Assignment solution firewall (detect assignment questions, refuse)
  - Evidence sufficiency checks
  - Unsupported claim rejection
  - Integration with answerer
- **Dependencies:** Task 2.1 (faithfulness)
- **Priority:** 🟡 Important (safety requirement)

#### Task 2.3: Enhance Citation System
- **Time:** 1-2 hours
- **Files:**
  - Update `src/utils/citations.py` - Proper citation formatting
  - Update `src/rag/answerer.py` - Include page/section metadata
- **Action:**
  - Extract page numbers and sections from primary texts
  - Format citations consistently
  - Include in response metadata
- **Dependencies:** Task 1.2 (primary text ingestion)
- **Priority:** 🟡 Important (thesis requirement)

---

### Phase 3: D-ID Integration & Video Generation (Week 3)
**Goal:** Wire D-ID into API for video generation

#### Task 3.1: Wire D-ID into API Endpoint
- **Time:** 1-2 hours
- **File:** `src/server/main.py`
- **Action:**
  - Create `/ask/video` endpoint
  - Call `/ask` internally to get answer
  - Extract answer text (remove citations)
  - Call `did_create_talk()` with answer text
  - Poll with `did_wait_result()`
  - Return video URL or stream
- **Dependencies:** Task 1.3 (LLM integration), Task 0.2 (config)
- **Priority:** 🟡 Important (core feature)

#### Task 3.2: Add Persona-Specific D-ID Configuration
- **Time:** 30 minutes
- **Files:**
  - Update `src/config.py` - Add persona D-ID configs
  - Update `src/server/deps.py` - Use persona-specific voice/image URLs
- **Action:**
  - Configure voice presets per philosopher
  - Configure source image/video URLs
  - Add to persona definitions
- **Dependencies:** Task 1.1 (personas), Task 3.1
- **Priority:** 🟡 Important (polish)

---

### Phase 4: Dialogue Management & Modes (Week 3-4)
**Goal:** Implement Individual and Collective modes

#### Task 4.1: Create Dialogue Manager
- **Time:** 2-3 hours
- **File:** `src/dialogue/manager.py`
- **Action:**
  - Conversation history management
  - Context tracking across turns
  - Turn-taking logic
  - Session management
- **Dependencies:** Task 1.3 (LLM integration)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 4.2: Implement Mode Controller
- **Time:** 2-3 hours
- **File:** `src/dialogue/mode_controller.py`
- **Action:**
  - Individual Mode: Single-student tracking, personalized follow-up
  - Collective Mode: Multi-speaker turn-taking, peer acknowledgment, name recognition
  - Mode switching logic
  - Integration with dialogue manager
- **Dependencies:** Task 4.1 (dialogue manager)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 4.3: Update API for Mode Support
- **Time:** 1 hour
- **File:** `src/server/main.py`
- **Action:**
  - Add mode parameter to `/ask` endpoint
  - Integrate mode controller
  - Handle Individual vs Collective logic
  - Update request/response models
- **Dependencies:** Task 4.2 (mode controller)
- **Priority:** 🔴 Critical (thesis requirement)

---

### Phase 5: Multi-Avatar Debate System (Week 4-5)
**Goal:** Implement debate orchestration between avatars

#### Task 5.1: Implement Debate Orchestrator
- **Time:** 3-4 hours
- **File:** `src/dialogue/debate_orchestrator.py`
- **Action:**
  - Turn-based dialogue between avatars
  - Topic-grounded retrieval from respective primary texts
  - Debate request handling from students
  - Response synthesis across avatars
- **Dependencies:** Task 1.3 (LLM), Task 1.4 (hybrid retrieval), Task 4.1 (dialogue manager)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 5.2: Add Debate Endpoint to API
- **Time:** 1 hour
- **File:** `src/server/main.py`
- **Action:**
  - Create `/ask/debate` endpoint
  - Accept topic/question from student
  - Orchestrate debate between Tocqueville and Weber
  - Return debate transcript
- **Dependencies:** Task 5.1 (debate orchestrator)
- **Priority:** 🔴 Critical (thesis requirement)

---

### Phase 6: ASR Integration (Week 5)
**Goal:** Add audio input processing

#### Task 6.1: Implement ASR Transcriber
- **Time:** 2-3 hours
- **File:** `src/asr/transcriber.py`
- **Action:**
  - Choose ASR provider (Whisper recommended for local-first)
  - Implement audio → text transcription
  - Add voice activity detection
  - Error handling and fallbacks
- **Dependencies:** Task 0.2 (requirements.txt)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 6.2: Integrate ASR into Pipeline
- **Time:** 1-2 hours
- **Files:**
  - Update `src/server/main.py` - Add audio input endpoint
  - Update dialogue manager - Handle audio input
- **Action:**
  - Create `/ask/audio` endpoint
  - Process audio → text → RAG → response
  - Return text response (video generation separate)
- **Dependencies:** Task 6.1 (ASR), Task 4.1 (dialogue manager)
- **Priority:** 🔴 Critical (thesis requirement)

---

### Phase 7: Zoom SDK Integration (Week 5-6)
**Goal:** Full Zoom integration for audio/video

#### Task 7.1: Implement Zoom Audio Capture
- **Time:** 3-4 hours
- **File:** `src/zoom/audio_capture.py`
- **Action:**
  - Zoom SDK setup for audio capture
  - Real-time audio streaming
  - Integration with ASR
  - Multi-speaker handling
- **Dependencies:** Task 6.1 (ASR), Task 0.2 (requirements)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 7.2: Implement Zoom Video Streaming
- **Time:** 3-4 hours
- **File:** `src/zoom/video_stream.py`
- **Action:**
  - Virtual camera setup for avatar output
  - Stream D-ID video to Zoom
  - Real-time video streaming
  - Integration with mode controller
- **Dependencies:** Task 3.1 (D-ID integration), Task 4.2 (mode controller)
- **Priority:** 🔴 Critical (thesis requirement)

#### Task 7.3: End-to-End Integration
- **Time:** 2-3 hours
- **Files:** Multiple
- **Action:**
  - Connect all components: Zoom → ASR → RAG → LLM → D-ID → Zoom
  - Test Individual and Collective modes
  - Test debate functionality
  - Performance optimization
- **Dependencies:** All previous tasks
- **Priority:** 🔴 Critical (final integration)

---

### Phase 8: Instructor Materials & Testing (Week 6)
**Goal:** Complete parallel RAG and add tests

#### Task 8.1: Implement Instructor Materials Ingestion
- **Time:** 1-2 hours
- **File:** `src/ingest/instructor_ingest.py`
- **Action:**
  - Process instructor course materials
  - Chunk and embed separately
  - Store in instructor collection
- **Dependencies:** Task 1.2 (primary text ingestion pattern)
- **Priority:** 🟡 Important (thesis requirement)

#### Task 8.2: Add Basic Tests
- **Time:** 2-3 hours
- **Files:**
  - `tests/test_chunk.py` - Test chunking logic
  - `tests/test_retriever.py` - Test retrieval functionality
  - `tests/test_faithfulness.py` - Test faithfulness verification
- **Action:**
  - Unit tests for core functions
  - Integration tests for RAG pipeline
  - Mock external dependencies
- **Dependencies:** All core functionality
- **Priority:** 🟡 Important (quality assurance)

---

### Phase 9: Polish & Documentation (Week 6+)
**Goal:** Production readiness

#### Task 9.1: Error Handling & Validation
- **Time:** 2-3 hours
- **Files:** All
- **Action:**
  - Validate persona dict structure
  - Handle empty retrieval results
  - D-ID API error handling
  - Vector DB connection errors
  - Graceful degradation
- **Dependencies:** All previous tasks
- **Priority:** 🟡 Important (production readiness)

#### Task 9.2: Documentation & Examples
- **Time:** 2-3 hours
- **Files:**
  - Update README with setup instructions
  - Add API endpoint documentation
  - Create usage examples
  - Add troubleshooting guide
- **Dependencies:** All previous tasks
- **Priority:** 🟢 Nice to have

---

## Recommended Starting Point

**Start with Phase 0** - These are quick wins that unblock everything else:
1. Fix import paths (10 min) - **Do this first!**
2. Create infrastructure files (30 min)
3. Create utility files (45 min)

**Then move to Phase 1** - Core RAG functionality:
1. Update personas (1 hour)
2. Update primary text ingestion (1.5 hours)
3. Integrate LLM (2-3 hours) - **Critical**
4. Implement hybrid retrieval (3-4 hours) - **Critical**

This gets you a working RAG system that can answer questions accurately. Then proceed through phases based on thesis timeline priorities.

---

## Time Estimates Summary

| Phase | Tasks | Total Time | Priority |
|-------|-------|------------|----------|
| Phase 0: Foundation | 3 tasks | ~1.5 hours | 🔴 Critical |
| Phase 1: Core RAG | 4 tasks | ~8-10 hours | 🔴 Critical |
| Phase 2: Faithfulness | 3 tasks | ~6-9 hours | 🔴 Critical |
| Phase 3: D-ID | 2 tasks | ~2-3 hours | 🟡 Important |
| Phase 4: Modes | 3 tasks | ~5-7 hours | 🔴 Critical |
| Phase 5: Debates | 2 tasks | ~4-5 hours | 🔴 Critical |
| Phase 6: ASR | 2 tasks | ~3-5 hours | 🔴 Critical |
| Phase 7: Zoom SDK | 3 tasks | ~8-11 hours | 🔴 Critical |
| Phase 8: Testing | 2 tasks | ~3-5 hours | 🟡 Important |
| Phase 9: Polish | 2 tasks | ~4-6 hours | 🟡 Important |
| **TOTAL** | **26 tasks** | **~47-65 hours** | |

**Estimated Timeline:** 6-8 weeks of focused development (assuming 8-10 hours/week)

---

## Dependencies Graph

```
Phase 0 (Foundation)
  ↓
Phase 1 (Core RAG)
  ├─→ Phase 2 (Faithfulness)
  ├─→ Phase 3 (D-ID)
  └─→ Phase 4 (Modes)
      ├─→ Phase 5 (Debates)
      └─→ Phase 6 (ASR)
          └─→ Phase 7 (Zoom SDK)
              └─→ Phase 8 (Testing)
                  └─→ Phase 9 (Polish)
```

**Key Insight:** Phase 0 and Phase 1 can be done in parallel after Phase 0. Phase 2-7 have clear dependencies. Phase 8-9 can be done incrementally as features are completed.

---

## Temporary Files (To Delete Later)

The following files were created for quick testing/demo purposes and should be removed later:
- `test_demo.py` - Quick test script for API endpoints
- `QUICK_START.md` - Quick setup guide for presentation

These are temporary utilities and not part of the final project structure.

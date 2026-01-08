# Data Flow - Philosophy Avatar System

This document explains how data flows through the system from ingestion to voice response.

---

## 1. Data Ingestion Flow (One-Time Setup)

### Step 1: Raw Text Input
```
data/raw/tocqueville/
  ├── democracy_in_america.txt  (Project Gutenberg format)
  └── ...
data/raw/weber/
  ├── protestant_ethic.txt
  └── economy_and_society.txt
```

### Step 2: Text Processing (`src/ingest/primary_text_ingest.py`)
```
Raw Text (with Gutenberg headers/footers)
  ↓
strip_gutenberg_header_footer()
  ↓
clean_wiki_text()  (normalize whitespace, remove citations)
  ↓
Processed Text
  ↓
data/processed/
  ├── tocqueville_democracy_in_america.txt
  ├── weber_protestant_ethic.txt
  └── ...
```

### Step 3: Chunking & Embedding (`src/ingest/embed_and_upsert.py`)
```
Processed Text File
  ↓
semantic_chunks()  (split by sentences, max 500 tokens)
  ↓
List of Text Chunks
  ↓
get_embedder()  (SentenceTransformer or OpenAI)
  ↓
Embeddings (384-dim vectors for all-MiniLM-L6-v2)
  ↓
ChromaDB Collection
  ├── documents: [chunk1, chunk2, ...]
  ├── embeddings: [[0.1, 0.2, ...], [0.3, 0.4, ...], ...]
  ├── metadatas: [{"source": "tocqueville_democracy_in_america.txt", "chunk": 0}, ...]
  └── ids: [uuid1, uuid2, ...]
```

**Storage:**
- **Collection `avatars`**: Stores Tocqueville & Weber primary texts
- **Collection `instructor`**: Stores instructor course materials (optional)
- **Location**: `./vectordb/` (persistent ChromaDB)

---

## 2. Query/Response Flow (Runtime)

### Step 1: User Query (Text)
```
User Question: "What is democracy according to Tocqueville?"
```

### Step 2: Cache Check (`src/rag/cache.py`)
```
Query + Persona Key
  ↓
MD5 Hash
  ↓
Check In-Memory Cache
  ↓
[If Found & Not Expired] → Return Cached Answer (instant)
[If Not Found] → Continue to Retrieval
```

### Step 3: Retrieval (`src/rag/retriever.py`)
```
User Query
  ↓
Embed Query (same embedding model as ingestion)
  ↓
ChromaDB Vector Search (cosine similarity)
  ↓
Top K=2 Chunks (documents + metadata + distances)
  ↓
Context: "\n\n".join([chunk[:300] for chunk in chunks])
```

**Data Retrieved:**
- **Documents**: Text chunks (truncated to 300 chars each)
- **Metadata**: `{"source": "tocqueville_democracy_in_america.txt", "chunk": 42}`
- **Distances**: Similarity scores (lower = more similar)

### Step 4: Prompt Construction (`src/rag/streaming_answerer.py`)
```
System Prompt (from src/rag/prompts.py)
  ├── TOCQUEVILLE_SYSTEM_TEMPLATE or
  └── WEBER_SYSTEM_TEMPLATE
  ↓
Full Prompt:
  System: [Persona instructions]
  Context: [Retrieved chunks]
  Question: [User query]
  Answer:
```

### Step 5: LLM Generation (`src/rag/streaming_answerer.py`)
```
Full Prompt
  ↓
Ollama HTTP API (POST /api/generate)
  ├── model: "mistral"
  ├── stream: true
  └── options: {temperature: 0.6, num_predict: 1000, ...}
  ↓
Streaming Response (token-by-token)
  ↓
Yield each token as it's generated
```

### Step 6: Response Assembly
```
Token Stream
  ↓
Buffer until complete sentence (ends with . ! ?)
  ↓
Complete Sentences
  ↓
[Cache Answer] (for future queries)
```

---

## 3. Voice Interaction Flow (Runtime with Audio)

### Step 1: Audio Input (`src/voice_interaction.py`)
```
Microphone
  ↓
record_audio()  (5 seconds, 16kHz, mono, float32)
  ↓
Temporary WAV File
```

### Step 2: Speech-to-Text (`src/voice_interaction.py`)
```
WAV File
  ↓
Whisper Model (base)  (cached after first load)
  ↓
transcribe_audio()
  ↓
Text: "What is democracy according to Tocqueville?"
  ↓
[Delete temp file]
```

### Step 3: Query Processing (Same as Query/Response Flow)
```
Text Query
  ↓
[Cache Check] → [Retrieval] → [LLM Generation]
  ↓
Streaming Token Response
```

### Step 4: Real-Time Speech Output (`src/voice_interaction.py`)
```
Token Stream
  ↓
Sentence Buffer
  ↓
Detect Complete Sentences (regex: [.!?]\s+)
  ↓
For Each Complete Sentence:
  avatar_start_speaking()  (trigger animation)
  ↓
  speak_text()  (pyttsx3, Reed voice, 210 WPM)
  ↓
  avatar_stop_speaking()  (return to idle)
  ↓
Audio Playback (immediate, doesn't wait for full response)
```

**TTS Details:**
- **Engine**: `pyttsx3` (local, no API)
- **Voice**: Reed (American male, en-US)
- **Speed**: 210 WPM (natural conversation)
- **Output**: System audio (speakers/headphones)

**Avatar Animation:**
- **Window**: PyQt5 QWidget (always-on-top)
- **Idle**: Static frame (mouth closed)
- **Speaking**: 8-frame animation loop @ 10 FPS
- **Signals**: Thread-safe PyQt signals for animation control

---

## 4. Complete End-to-End Flow

```
┌─────────────────────────────────────────────────────────────┐
│                    INGESTION (One-Time)                      │
└─────────────────────────────────────────────────────────────┘
Raw Text Files
  ↓
[primary_text_ingest.py] → Clean & Process
  ↓
[embed_and_upsert.py] → Chunk & Embed
  ↓
ChromaDB (Persistent Vector Store)
  ├── Collection: "avatars"
  └── Collection: "instructor"

┌─────────────────────────────────────────────────────────────┐
│                    RUNTIME (Per Query)                      │
└─────────────────────────────────────────────────────────────┘
User Voice Input
  ↓
[voice_interaction.py] → Record Audio (5s)
  ↓
[Whisper ASR] → Transcribe to Text
  ↓
[Cache Check] → Hit? Return instantly
  ↓ (miss)
[retriever.py] → Vector Search (k=2 chunks)
  ↓
[streaming_answerer.py] → Build Prompt
  ↓
[Ollama HTTP API] → Stream LLM Tokens
  ↓
[voice_interaction.py] → Buffer Sentences
  ↓
[AvatarWindow] → start_speaking() (animation starts)
  ↓
[pyttsx3 TTS] → Speak Each Sentence
  ↓
[AvatarWindow] → stop_speaking() (return to idle)
  ↓
User Hears + Sees Response (real-time)
```

---

## 5. Data Structures

### ChromaDB Collection Schema
```python
{
  "ids": ["uuid1", "uuid2", ...],
  "documents": [
    "Chunk text here...",
    "Another chunk...",
    ...
  ],
  "embeddings": [
    [0.1, 0.2, 0.3, ...],  # 384-dim vector
    [0.4, 0.5, 0.6, ...],
    ...
  ],
  "metadatas": [
    {"source": "tocqueville_democracy_in_america.txt", "chunk": 0},
    {"source": "tocqueville_democracy_in_america.txt", "chunk": 1},
    ...
  ]
}
```

### Cache Structure
```python
{
  "md5_hash(query+persona)": (answer_text, timestamp),
  ...
}
```

### Retrieval Result
```python
[
  (document_text, metadata_dict, distance_float),
  (document_text, metadata_dict, distance_float),
  ...
]
```

---

## 6. Key Data Transformations

1. **Text → Chunks**: Semantic sentence-based splitting (max 500 tokens)
2. **Chunks → Embeddings**: SentenceTransformer (384-dim vectors)
3. **Query → Embedding**: Same model as chunks (for similarity search)
4. **Embeddings → Similarity**: Cosine similarity in ChromaDB
5. **Chunks + Query → Prompt**: Template-based prompt construction
6. **Prompt → Tokens**: Ollama LLM generation (streaming)
7. **Tokens → Sentences**: Regex-based sentence detection
8. **Sentences → Audio**: pyttsx3 text-to-speech

---

## 7. Performance Characteristics

- **Ingestion**: ~1-5 minutes per book (depends on size)
- **Cache Hit**: <100ms (instant response)
- **Cache Miss**: 2-5 seconds (retrieval + first sentence)
- **Full Response**: 10-20 seconds (depends on length)
- **Streaming Start**: First sentence starts speaking within 2-5 seconds

---

## 8. Data Persistence

- **ChromaDB**: Persistent on disk (`./vectordb/`)
- **Cache**: In-memory only (cleared on restart)
- **Processed Texts**: Saved to `data/processed/` (for debugging)
- **Audio Files**: Temporary (deleted after transcription)



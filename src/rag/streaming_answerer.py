"""Streaming answerer for real-time conversational responses."""

from typing import Literal, Optional, Iterator
from src.rag.retriever import retrieve, get_collection_for_persona
from src.rag.prompts import get_persona_template, PERSONAS, INSTRUCTOR_SYSTEM_TEMPLATE
from src.rag.llm_client import call_llm
from src.rag.cache import get_cached_answer
from src.config import settings


def synthesize_answer_streaming(
    query: str,
    persona: Optional[dict],
    mode: Literal["avatar", "instructor"] = "avatar"
) -> Iterator[str]:
    """
    Stream answer tokens as they're generated for real-time conversation.
    
    Yields:
        Text chunks as they're generated
    """
    # Check cache first
    persona_key = persona.get("key", "") if persona else ""
    cached = get_cached_answer(query, persona_key)
    if cached:
        yield cached
        return
    
    # Quick retrieval (only 2 chunks for speed)
    if mode == "avatar":
        persona_key = persona.get("key", "").lower() if persona else ""
        # Use persona-specific collection (new approach)
        coll_name = get_collection_for_persona(persona_key)
        hits = retrieve(query, persona_key=persona_key, k=2)
        print(f"📚 Retrieval ({persona_key or 'unknown'}): {coll_name} hits={len(hits)}")
        if not hits:
            print("⚠️  No retrieval hits; responding without context")
        if persona_key in PERSONAS:
            sys = get_persona_template(persona_key)
        else:
            from src.rag.prompts import AVATAR_SYSTEM_TEMPLATE
            name = persona.get("name", "Unknown") if persona else "Unknown"
            core = persona.get("core", "philosophy") if persona else "philosophy"
            sys = AVATAR_SYSTEM_TEMPLATE.format(name=name, core=core, source="{source}", chunk="{chunk}")
    else:
        hits = retrieve(query, settings.coll_instructor, k=2)
        sys = INSTRUCTOR_SYSTEM_TEMPLATE.format(course=persona.get("course", "the course") if persona else "the course")
    
    # Minimal context for speed
    context = "\n\n".join([h[0][:300] for h in hits])  # Short chunks
    
    # Stream LLM response using HTTP API (more reliable than ollama library)
    try:
        import requests
        import json
        
        full_prompt = sys
        if context:
            full_prompt += f"\n\nContext: {context}\n\n"
        full_prompt += f"Question: {query}\n\nAnswer:"
        
        url = f"{settings.ollama_base_url}/api/generate"
        payload = {
            "model": settings.ollama_model,
            "prompt": full_prompt,
            "stream": True,
            "options": {
                "temperature": 0.6,
                "num_predict": 1000,
                "num_thread": 4,
                "numa": False,
                "top_p": 0.9,
                "top_k": 40,
            }
        }
        
        response = requests.post(url, json=payload, stream=True, timeout=60)
        response.raise_for_status()
        
        for line in response.iter_lines():
            if line:
                chunk = json.loads(line)
                if "response" in chunk:
                    yield chunk["response"]
                if chunk.get("done", False):
                    break
    except Exception as e:
        # Fallback to non-streaming
        from src.rag.llm_client import call_llm
        answer = call_llm(sys, query, context, temperature=0.6, max_tokens=1000, stream=False)
        yield answer


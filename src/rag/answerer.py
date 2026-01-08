from typing import Literal
from typing import Optional
import concurrent.futures
from src.rag.retriever import retrieve
from src.rag.prompts import (
    INSTRUCTOR_SYSTEM_TEMPLATE, 
    ANSWER_FORMAT,
    get_persona_template,
    PERSONAS
)
from src.rag.llm_client import call_llm
from src.rag.cache import get_cached_answer, cache_answer
from src.utils.citations import format_citations_list
from src.config import settings


def synthesize_answer(
    query: str, 
    persona: Optional[dict], 
    mode: Literal["avatar", "instructor"] = "avatar",
    use_cache: bool = True
) -> dict:
    """
    Synthesize an answer using RAG and LLM.
    
    Args:
        query: User question
        persona: Persona dictionary with "name" and optionally "key" (tocqueville/weber)
        mode: "avatar" or "instructor"
        
    Returns:
        Dictionary with system prompt, context, final answer, and hits
    """
    # Parallel processing: retrieve and prepare system prompt simultaneously
    persona_key = persona.get("key", "").lower() if persona else ""
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        # Submit retrieval task
        if mode == "avatar":
            # Use persona-specific collection (new approach)
            retrieval_future = executor.submit(retrieve, query, persona_key=persona_key, k=2)  # Only 2 chunks for speed
        else:
            retrieval_future = executor.submit(retrieve, query, collection_name=settings.coll_instructor, k=2)  # Only 2 chunks for speed
        
        # Prepare system prompt in parallel
        if mode == "avatar":
            if persona_key in PERSONAS:
                sys = get_persona_template(persona_key)
            else:
                name = persona.get("name", "Unknown") if persona else "Unknown"
                core = persona.get("core", "philosophy") if persona else "philosophy"
                from src.rag.prompts import AVATAR_SYSTEM_TEMPLATE
                sys = AVATAR_SYSTEM_TEMPLATE.format(
                    name=name, 
                    core=core, 
                    source="{source}", 
                    chunk="{chunk}"
                )
        else:
            sys = INSTRUCTOR_SYSTEM_TEMPLATE.format(
                course=persona.get("course", "the course") if persona else "the course"
            )
        
        # Get retrieval results
        hits = retrieval_future.result()

    # Check cache first for instant responses
    persona_key = persona.get("key", "") if persona else ""
    if use_cache:
        cached = get_cached_answer(query, persona_key)
        if cached:
            return {
                "system": sys,
                "context": "Cached response",
                "final": ANSWER_FORMAT.format(answer=cached, citations=""),
                "hits": hits[:1],
                "answer": cached,
                "cached": True
            }
    
    # Build context from retrieved chunks (full chunks, no truncation for quality)
    context = "\n\n".join([f"[Chunk {i+1}]: {h[0]}" for i, h in enumerate(hits)])
    
    # Format citations
    citations = format_citations_list(hits, max_citations=3)
    
    # Generate answer using LLM - optimized for fast, conversational responses
    try:
        answer = call_llm(
            system_prompt=sys,
            user_prompt=query,
            context=context,
            temperature=0.6,
            max_tokens=1000,
            stream=True  # Enable streaming for faster response start
        )
        
        # Cache the answer for future use
        if use_cache:
            cache_answer(query, persona_key, answer)
    except Exception as e:
        # Fallback to extractive if LLM fails
        answer = f"I encountered an error generating a response: {str(e)}\n\nHere is relevant context from the sources:\n\n{context[:800]}"

    return {
        "system": sys,
        "context": context,
        "final": ANSWER_FORMAT.format(answer=answer, citations=citations),
        "hits": hits,
        "answer": answer,  # Raw answer without formatting
    }


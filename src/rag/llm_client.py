"""LLM client for generating answers with different providers."""

from typing import Optional
import requests
from src.config import settings


def call_llm(
    system_prompt: str,
    user_prompt: str,
    context: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 1000,
    stream: bool = False
) -> str:
    """
    Call LLM with system prompt, context, and user query.
    
    Args:
        system_prompt: System/instruction prompt
        user_prompt: User query/question
        context: Retrieved context chunks (optional)
        temperature: Sampling temperature
        max_tokens: Maximum tokens to generate
        
    Returns:
        Generated response text
        
    Raises:
        RuntimeError: If LLM call fails
    """
    provider = settings.llm_provider.lower()
    
    if provider == "ollama":
        return _call_ollama(system_prompt, user_prompt, context, temperature, max_tokens, stream)
    elif provider == "openai":
        return _call_openai(system_prompt, user_prompt, context, temperature, max_tokens)
    elif provider == "anthropic":
        return _call_anthropic(system_prompt, user_prompt, context, temperature, max_tokens)
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


def _call_ollama(
    system_prompt: str,
    user_prompt: str,
    context: Optional[str],
    temperature: float,
    max_tokens: int,
    stream: bool = False
) -> str:
    """Call Ollama API for local LLM."""
    try:
        import ollama
    except ImportError:
        # Fallback to requests if ollama library not available
        return _call_ollama_http(system_prompt, user_prompt, context, temperature, max_tokens)
    
    # Construct full prompt
    full_prompt = system_prompt
    if context:
        full_prompt += f"\n\nContext from retrieved sources:\n{context}\n\n"
    full_prompt += f"\n\nUser question: {user_prompt}\n\nAnswer:"
    
    try:
        if stream:
            # Streaming for faster response start
            response_text = ""
            for chunk in ollama.generate(
                model=settings.ollama_model,
                prompt=full_prompt,
                stream=True,
                options={
                    "temperature": temperature,
                    "num_predict": max_tokens,
                    "num_thread": 4,
                    "numa": False,
                    "top_p": 0.9,
                    "top_k": 40,
                }
            ):
                response_text += chunk.get("response", "")
            return response_text.strip()
        else:
            response = ollama.generate(
                model=settings.ollama_model,
                prompt=full_prompt,
                options={
                    "temperature": temperature,
                    "num_predict": max_tokens,
                    "num_thread": 4,
                    "numa": False,
                    "top_p": 0.9,
                    "top_k": 40,
                }
            )
            return response.get("response", "").strip()
    except Exception as e:
        # Fallback to HTTP API
        return _call_ollama_http(system_prompt, user_prompt, context, temperature, max_tokens, stream)


def _call_ollama_http(
    system_prompt: str,
    user_prompt: str,
    context: Optional[str],
    temperature: float,
    max_tokens: int,
    stream: bool = False
) -> str:
    """Call Ollama via HTTP API (fallback)."""
    # Construct full prompt
    full_prompt = system_prompt
    if context:
        full_prompt += f"\n\nContext from retrieved sources:\n{context}\n\n"
    full_prompt += f"\n\nUser question: {user_prompt}\n\nAnswer:"
    
    url = f"{settings.ollama_base_url}/api/generate"
    payload = {
        "model": settings.ollama_model,
        "prompt": full_prompt,
        "stream": stream,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
            "top_p": 0.9,
            "top_k": 40,
            "repeat_penalty": 1.1,
            "num_thread": 4,
            "numa": False,
        }
    }
    
    try:
        if stream:
            # Streaming for faster response
            response_text = ""
            response = requests.post(url, json=payload, stream=True, timeout=60)
            response.raise_for_status()
            for line in response.iter_lines():
                if line:
                    import json
                    chunk = json.loads(line)
                    if "response" in chunk:
                        response_text += chunk["response"]
                    if chunk.get("done", False):
                        break
            return response_text.strip()
        else:
            response = requests.post(url, json=payload, timeout=60)
            response.raise_for_status()
            result = response.json()
            return result.get("response", "").strip()
    except Exception as e:
        raise RuntimeError(f"Ollama HTTP API error: {str(e)}")


def _call_openai(
    system_prompt: str,
    user_prompt: str,
    context: Optional[str],
    temperature: float,
    max_tokens: int
) -> str:
    """Call OpenAI API."""
    if not settings.openai_api_key:
        raise RuntimeError("OpenAI API key not configured")
    
    try:
        from openai import OpenAI
    except ImportError:
        raise RuntimeError("OpenAI not installed. Install with: pip install openai")
    
    client = OpenAI(api_key=settings.openai_api_key)
    
    # Construct messages
    messages = [
        {"role": "system", "content": system_prompt}
    ]
    
    user_content = user_prompt
    if context:
        user_content = f"Context from retrieved sources:\n{context}\n\nQuestion: {user_prompt}"
    messages.append({"role": "user", "content": user_content})
    
    try:
        response = client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        raise RuntimeError(f"OpenAI API error: {str(e)}")


def _call_anthropic(
    system_prompt: str,
    user_prompt: str,
    context: Optional[str],
    temperature: float,
    max_tokens: int
) -> str:
    """Call Anthropic Claude API."""
    if not settings.anthropic_api_key:
        raise RuntimeError("Anthropic API key not configured")
    
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("Anthropic not installed. Install with: pip install anthropic")
    
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    
    # Construct user message
    user_content = user_prompt
    if context:
        user_content = f"Context from retrieved sources:\n{context}\n\nQuestion: {user_prompt}"
    
    try:
        message = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_content}
            ]
        )
        return message.content[0].text.strip()
    except Exception as e:
        raise RuntimeError(f"Anthropic API error: {str(e)}")


"""Simple in-memory cache for question-answer pairs to speed up responses."""

from typing import Optional, Dict
import hashlib
import time

# Simple in-memory cache with TTL
_cache: Dict[str, tuple[str, float]] = {}
_cache_ttl = 3600  # 1 hour TTL


def _hash_query(query: str, persona_key: str) -> str:
    """Create hash key for query + persona."""
    combined = f"{persona_key}:{query.lower().strip()}"
    return hashlib.md5(combined.encode()).hexdigest()


def get_cached_answer(query: str, persona_key: str) -> Optional[str]:
    """
    Get cached answer if available and not expired.
    
    Returns:
        Cached answer or None if not found/expired
    """
    key = _hash_query(query, persona_key)
    
    if key in _cache:
        answer, timestamp = _cache[key]
        if time.time() - timestamp < _cache_ttl:
            return answer
        else:
            # Expired, remove it
            del _cache[key]
    
    return None


def cache_answer(query: str, persona_key: str, answer: str) -> None:
    """Cache an answer for future use."""
    key = _hash_query(query, persona_key)
    _cache[key] = (answer, time.time())
    
    # Simple cleanup: remove old entries if cache gets too large
    if len(_cache) > 100:
        current_time = time.time()
        expired_keys = [
            k for k, (_, ts) in _cache.items()
            if current_time - ts >= _cache_ttl
        ]
        for k in expired_keys:
            del _cache[k]


def clear_cache() -> None:
    """Clear all cached answers."""
    _cache.clear()




from typing import List, Tuple, Optional
import chromadb
from src.config import settings
from src.rag.embeddings import configured_embedding_model, embed_texts

# Global client and collections cache for faster access
_chroma_client: Optional[chromadb.PersistentClient] = None
_collections_cache: dict = {}


def get_chroma_client() -> chromadb.PersistentClient:
    """Get or create the global ChromaDB client (singleton pattern)."""
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=settings.vector_db_path)
    return _chroma_client


def get_collection(name: str):
    """Get or create a collection (cached for faster access)."""
    global _collections_cache
    if name not in _collections_cache:
        client = get_chroma_client()
        _collections_cache[name] = client.get_or_create_collection(name=name)
    return _collections_cache[name]


def initialize_vector_db():
    """
    Pre-initialize vector database connections and collections at startup.
    This reduces latency when retrieving context during conversations.
    """
    print("🔄 Initializing vector database...")
    try:
        # Pre-load the ChromaDB client
        client = get_chroma_client()
        
        # Pre-load all persona-specific collections
        persona_collections = [
            settings.coll_tocqueville,
            settings.coll_weber,
            settings.coll_kant,
        ]
        
        total_chunks = 0
        for coll_name in persona_collections:
            try:
                coll = get_collection(coll_name)
                count = coll.count()
                total_chunks += count
                if count > 0:
                    # Warm up using the same model used for document embeddings.
                    coll.query(query_embeddings=embed_texts(["test"]), n_results=1)
                    print(f"   ✓ {coll_name}: {count} chunks")
            except Exception as e:
                print(f"   ⚠️  {coll_name}: {e}")
        
        # Also pre-load legacy avatars collection (for backward compatibility)
        try:
            avatars_collection = get_collection(settings.coll_avatars)
            avatars_count = avatars_collection.count()
            if avatars_count > 0:
                avatars_collection.query(
                    query_embeddings=embed_texts(["test"]), n_results=1
                )
                print(f"   ✓ {settings.coll_avatars} (legacy): {avatars_count} chunks")
                total_chunks += avatars_count
        except Exception:
            pass  # Legacy collection may not exist
        
        # Pre-load instructor collection
        try:
            instructor_collection = get_collection(settings.coll_instructor)
            instructor_count = instructor_collection.count()
            if instructor_count > 0:
                print(f"   ✓ {settings.coll_instructor}: {instructor_count} chunks")
        except Exception:
            pass
        
        print(f"✅ Vector DB initialized ({total_chunks} total chunks across all collections)")
        
        # Pre-load embedding model if using local embeddings
        if settings.embeddings_provider == "local":
            print("🔄 Pre-loading embedding model...")
            embed_texts(["warmup"])
            print(f"✅ Embedding model loaded: {configured_embedding_model()}")
        
        print("✅ Vector DB ready for fast retrieval")
        return True
    except Exception as e:
        print(f"⚠️  Vector DB initialization warning: {e}")
        print("   Continuing anyway - will initialize on first use")
        return False


def get_collection_for_persona(persona_key: str) -> str:
    """
    Get the collection name for a given persona.
    
    Args:
        persona_key: Persona key (e.g., "tocqueville", "weber", "kant")
        
    Returns:
        Collection name for that persona
    """
    from src.config import settings
    
    persona_key = persona_key.lower() if persona_key else ""
    collection_map = {
        "tocqueville": settings.coll_tocqueville,
        "weber": settings.coll_weber,
        "kant": settings.coll_kant,
    }
    
    # Return persona-specific collection if available, otherwise fallback to avatars
    return collection_map.get(persona_key, settings.coll_avatars)


def retrieve(query: str, collection_name: str = None, persona_key: str = None, k: int = 5) -> List[Tuple[str, dict, float]]:
    """
    Retrieve relevant chunks from vector database.
    
    Args:
        query: Query text
        collection_name: Explicit collection name (optional, overrides persona_key)
        persona_key: Persona key to determine collection (e.g., "tocqueville", "weber", "kant")
        k: Number of results to return
        
    Returns:
        List of (document, metadata, distance) tuples
    """
    # Determine collection name
    if collection_name:
        coll_name = collection_name
    elif persona_key:
        coll_name = get_collection_for_persona(persona_key)
    else:
        # Fallback to avatars collection
        coll_name = settings.coll_avatars
    
    if not query or k <= 0:
        return []

    try:
        coll = get_collection(coll_name)
        count = coll.count()
    except Exception as exc:
        print(f"Vector collection '{coll_name}' is unavailable: {exc}")
        return []
    if count == 0:
        return []

    res = coll.query(
        query_embeddings=embed_texts([query]),
        n_results=min(k, count),
        include=["documents", "metadatas", "distances"],
    )
    docs = (res.get("documents") or [[]])[0] or []
    metas = (res.get("metadatas") or [[]])[0] or []
    dists = (res.get("distances") or [[]])[0] or []
    return list(zip(docs, metas, dists))


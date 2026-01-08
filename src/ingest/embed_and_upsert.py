import chromadb
from sentence_transformers import SentenceTransformer
import os, pathlib, uuid
from typing import Optional
from src.utils.chunk import semantic_chunks
from src.config import settings


def get_embedder():
    if settings.embeddings_provider == "openai":
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)
        def emb(texts):
            resp = client.embeddings.create(model="text-embedding-3-small", input=texts)
            return [d.embedding for d in resp.data]
        return emb
    else:
        model = SentenceTransformer(settings.sentence_transformer)
        return lambda texts: model.encode(texts, normalize_embeddings=True).tolist()


def get_collection(name: str):
    client = chromadb.PersistentClient(path=settings.vector_db_path)
    return client.get_or_create_collection(name=name)


def detect_author_from_filename(filename: str) -> Optional[str]:
    """
    Detect author from filename.
    Returns: 'tocqueville', 'weber', 'kant', or None
    """
    filename_lower = filename.lower()
    if filename_lower.startswith("tocqueville"):
        return "tocqueville"
    elif filename_lower.startswith("weber"):
        return "weber"
    elif filename_lower.startswith("kant") or "immanuel" in filename_lower:
        return "kant"
    return None


def upsert_folder_to_coll(processed_dir: str, coll_name: str):
    """
    Upsert files to collection(s). 
    If coll_name is 'avatars', creates separate collections per author.
    Otherwise, uses the specified collection name.
    """
    embed = get_embedder()
    processed = pathlib.Path(processed_dir)
    
    # Check if directory exists and has files
    if not processed.exists():
        print(f"Skipping {processed_dir} - directory does not exist")
        return
    
    txt_files = list(processed.glob("*.txt"))
    if not txt_files:
        print(f"Skipping {processed_dir} - no .txt files found")
        return
    
    # Group files by author if using 'avatars' collection (for backward compatibility)
    # Otherwise, use single collection
    if coll_name == "avatars":
        # New approach: separate collections per author
        author_collections = {}  # {author: {docs, metadatas, ids}}
        
        for p in txt_files:
            author = detect_author_from_filename(p.name)
            if not author:
                print(f"⚠️  Could not detect author from filename: {p.name}, skipping")
                continue
            
            if author not in author_collections:
                author_collections[author] = {"docs": [], "metadatas": [], "ids": []}
            
            txt = p.read_text(encoding="utf-8")
            chunks = semantic_chunks(txt)
            for i, ch in enumerate(chunks):
                author_collections[author]["docs"].append(ch["text"])
                author_collections[author]["metadatas"].append({
                    "source": p.name, 
                    "chunk": i,
                    "author": author  # Add author to metadata
                })
                author_collections[author]["ids"].append(str(uuid.uuid4()))
        
        # Upsert to separate collections per author
        for author, data in author_collections.items():
            if not data["docs"]:
                continue
            
            # Get collection name for this author
            from src.config import settings
            coll_map = {
                "tocqueville": settings.coll_tocqueville,
                "weber": settings.coll_weber,
                "kant": settings.coll_kant,
            }
            author_coll_name = coll_map.get(author, f"avatars_{author}")
            coll = get_collection(author_coll_name)
            
            vecs = embed(data["docs"])
            coll.upsert(
                documents=data["docs"], 
                embeddings=vecs, 
                metadatas=data["metadatas"], 
                ids=data["ids"]
            )
            print(f"✅ Upserted {len(data['ids'])} chunks into '{author_coll_name}' collection (author: {author})")
    else:
        # Legacy: single collection for instructor or other collections
        docs, metadatas, ids = [], [], []
        
        for p in txt_files:
            txt = p.read_text(encoding="utf-8")
            chunks = semantic_chunks(txt)
            for i, ch in enumerate(chunks):
                docs.append(ch["text"])
                metadatas.append({"source": p.name, "chunk": i})
                ids.append(str(uuid.uuid4()))
        
        if not docs:
            print(f"Skipping {processed_dir} - no chunks generated")
            return
        
        coll = get_collection(coll_name)
        vecs = embed(docs)
        coll.upsert(documents=docs, embeddings=vecs, metadatas=metadatas, ids=ids)
        print(f"✅ Upserted {len(ids)} chunks into '{coll_name}' collection")


if __name__ == "__main__":
    upsert_folder_to_coll("data/processed", settings.coll_avatars)
    # For instructor corpus, preprocess separately into data/processed_instructor
    upsert_folder_to_coll("data/processed_instructor", settings.coll_instructor)


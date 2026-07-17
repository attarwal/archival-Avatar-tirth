import hashlib
import pathlib
from typing import Optional

import chromadb

from src.ingest.corpus import (
    CORPUS_PIPELINE,
    EXPECTED_AUTHOR_COUNTS,
    PRIMARY_TEXT_MANIFEST,
    REPOSITORY_ROOT,
    CorpusSource,
    stable_chunk_id,
)
from src.rag.embeddings import configured_embedding_model, get_embedder
from src.utils.chunk import semantic_chunks
from src.config import settings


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


def _existing_source_record_ids(collection, source_names: set[str]) -> list[str]:
    """Find prior managed or legacy records for tracked source files."""

    existing = collection.get(include=["metadatas"])
    ids_to_delete = []
    for record_id, metadata in zip(
        existing.get("ids") or [], existing.get("metadatas") or []
    ):
        metadata = metadata or {}
        if (
            metadata.get("source") in source_names
            or metadata.get("corpus_pipeline") == CORPUS_PIPELINE
        ):
            ids_to_delete.append(record_id)
    return ids_to_delete


def _source_records(source: CorpusSource, root: pathlib.Path):
    processed_file = source.processed_file(root)
    if not processed_file.is_file():
        raise FileNotFoundError(
            f"Processed corpus source is missing: {processed_file}. "
            "Run python -m src.ingest.build_corpus."
        )
    chunks = semantic_chunks(processed_file.read_text(encoding="utf-8"))
    if len(chunks) != source.expected_chunks:
        raise ValueError(
            f"{source.source_name} produced {len(chunks)} chunks; "
            f"expected {source.expected_chunks}"
        )
    for index, chunk in enumerate(chunks):
        yield (
            stable_chunk_id(source, index),
            chunk["text"],
            {
                "author": source.author,
                "chunk": index,
                "corpus_pipeline": CORPUS_PIPELINE,
                "embedding_model": configured_embedding_model(),
                "source": source.source_name,
            },
        )


def synchronize_primary_corpus(
    manifest: tuple[CorpusSource, ...] = PRIMARY_TEXT_MANIFEST,
    root: pathlib.Path = REPOSITORY_ROOT,
) -> dict[str, int]:
    """Replace tracked source records with one deterministic corpus snapshot."""

    embed = get_embedder()
    counts: dict[str, int] = {}
    authors = dict.fromkeys(source.author for source in manifest)
    for author in authors:
        sources = tuple(source for source in manifest if source.author == author)
        collection = get_collection(sources[0].collection_name)
        previous_ids = _existing_source_record_ids(
            collection, {source.source_name for source in sources}
        )

        records = [
            record for source in sources for record in _source_records(source, root)
        ]
        ids = [record[0] for record in records]
        documents = [record[1] for record in records]
        metadatas = [record[2] for record in records]
        if documents:
            collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embed(documents),
                metadatas=metadatas,
            )
        stale_ids = [record_id for record_id in previous_ids if record_id not in ids]
        if stale_ids:
            collection.delete(ids=stale_ids)
        counts[author] = len(ids)
        expected = EXPECTED_AUTHOR_COUNTS.get(author)
        if expected is not None and counts[author] != expected:
            raise ValueError(
                f"{author} corpus has {counts[author]} chunks; expected {expected}"
            )
        print(
            f"Upserted {counts[author]} synchronized chunks into "
            f"'{sources[0].collection_name}'"
        )
    return counts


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
    
    txt_files = sorted(processed.glob("*.txt"))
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
                identity = f"{p.name}:{i}"
                author_collections[author]["ids"].append(
                    hashlib.sha256(identity.encode("utf-8")).hexdigest()
                )
        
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
            
            previous_ids = _existing_source_record_ids(
                coll, {metadata["source"] for metadata in data["metadatas"]}
            )
            vecs = embed(data["docs"])
            coll.upsert(
                documents=data["docs"], 
                embeddings=vecs, 
                metadatas=data["metadatas"], 
                ids=data["ids"]
            )
            stale_ids = [
                record_id
                for record_id in previous_ids
                if record_id not in data["ids"]
            ]
            if stale_ids:
                coll.delete(ids=stale_ids)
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
                identity = f"{p.name}:{i}"
                ids.append(hashlib.sha256(identity.encode("utf-8")).hexdigest())
        
        if not docs:
            print(f"Skipping {processed_dir} - no chunks generated")
            return
        
        coll = get_collection(coll_name)
        previous_ids = _existing_source_record_ids(
            coll, {metadata["source"] for metadata in metadatas}
        )
        vecs = embed(docs)
        coll.upsert(documents=docs, embeddings=vecs, metadatas=metadatas, ids=ids)
        stale_ids = [record_id for record_id in previous_ids if record_id not in ids]
        if stale_ids:
            coll.delete(ids=stale_ids)
        print(f"✅ Upserted {len(ids)} chunks into '{coll_name}' collection")


if __name__ == "__main__":
    synchronize_primary_corpus()
    # For instructor corpus, preprocess separately into data/processed_instructor
    upsert_folder_to_coll("data/processed_instructor", settings.coll_instructor)


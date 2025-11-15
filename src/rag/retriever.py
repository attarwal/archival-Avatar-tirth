from typing import List, Tuple
import chromadb
from chromadb.config import Settings as ChromaSettings
from src.config import settings


def get_collection(name: str):
    client = chromadb.Client(
        ChromaSettings(persist_directory=settings.vector_db_path)
    )
    return client.get_or_create_collection(name=name)


def retrieve(query: str, collection_name: str, k: int = 5) -> List[Tuple[str, dict, float]]:
    coll = get_collection(collection_name)
    res = coll.query(query_texts=[query], n_results=k, include=["documents", "metadatas", "distances"])
    docs = res["documents"][0]
    metas = res["metadatas"][0]
    dists = res["distances"][0]
    return list(zip(docs, metas, dists))


import chromadb
from chromadb.config import Settings as ChromaSettings
from sentence_transformers import SentenceTransformer
import os, pathlib, uuid
from utils.chunk import semantic_chunks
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
    client = chromadb.Client(
        ChromaSettings(persist_directory=settings.vector_db_path)
    )
    return client.get_or_create_collection(name=name)


def upsert_folder_to_coll(processed_dir: str, coll_name: str):
    coll = get_collection(coll_name)
    embed = get_embedder()
    processed = pathlib.Path(processed_dir)
    docs, metadatas, ids = [], [], []
    for p in processed.glob("*.txt"):
        txt = p.read_text(encoding="utf-8")
        chunks = semantic_chunks(txt)
        for i, ch in enumerate(chunks):
            docs.append(ch["text"])
            metadatas.append({"source": p.name, "chunk": i})
            ids.append(str(uuid.uuid4()))
    vecs = embed(docs)
    coll.upsert(documents=docs, embeddings=vecs, metadatas=metadatas, ids=ids)
    print(f"Upserted {len(ids)} chunks into {coll_name}")


if __name__ == "__main__":
    upsert_folder_to_coll("data/processed", settings.coll_avatars)
    # For instructor corpus, preprocess separately into data/processed_instructor
    upsert_folder_to_coll("data/processed_instructor", settings.coll_instructor)


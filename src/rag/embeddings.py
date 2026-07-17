"""Shared embedding configuration for corpus documents and RAG queries."""

from __future__ import annotations

from functools import lru_cache
from typing import Callable, Sequence

from src.config import settings


EmbeddingFunction = Callable[[Sequence[str]], list[list[float]]]
DEFAULT_OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"


def configured_embedding_model() -> str:
    """Return the model selected by the current embedding provider."""

    if settings.embeddings_provider == "openai":
        return getattr(
            settings, "openai_embedding_model", DEFAULT_OPENAI_EMBEDDING_MODEL
        )
    return settings.sentence_transformer


@lru_cache(maxsize=4)
def _local_model(model_name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def get_embedder() -> EmbeddingFunction:
    """Build an embedding callable from the shared application settings."""

    provider = settings.embeddings_provider.lower()
    model_name = configured_embedding_model()
    if provider == "openai":
        from openai import OpenAI

        client = OpenAI(api_key=settings.openai_api_key)

        def embed_openai(texts: Sequence[str]) -> list[list[float]]:
            if not texts:
                return []
            response = client.embeddings.create(model=model_name, input=list(texts))
            return [item.embedding for item in response.data]

        return embed_openai
    if provider != "local":
        raise ValueError(f"Unsupported embeddings provider: {provider}")

    model = _local_model(model_name)

    def embed_local(texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return model.encode(
            list(texts), normalize_embeddings=True
        ).tolist()

    return embed_local


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Embed text using the same configured model everywhere."""

    return get_embedder()(texts)

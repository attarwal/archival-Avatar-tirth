from pathlib import Path

import pytest

from src.ingest.corpus import (
    EXPECTED_AUTHOR_COUNTS,
    PRIMARY_TEXT_MANIFEST,
    CorpusSource,
    stable_chunk_id,
)
from src.ingest.primary_text_ingest import (
    preprocess_manifest,
    preprocess_text,
)
from src.utils.chunk import semantic_chunks


def test_manifest_tracks_expected_persona_counts():
    totals = {}
    for source in PRIMARY_TEXT_MANIFEST:
        totals[source.author] = totals.get(source.author, 0) + source.expected_chunks

    assert totals == EXPECTED_AUTHOR_COUNTS == {"tocqueville": 394, "kant": 180}


def test_raw_sources_produce_declared_chunk_counts():
    for source in PRIMARY_TEXT_MANIFEST:
        raw = source.raw_file().read_text(encoding="utf-8")
        processed = preprocess_text(raw)
        assert len(semantic_chunks(processed)) == source.expected_chunks


def test_preprocessing_is_deterministic(tmp_path):
    source = CorpusSource(
        author="kant",
        raw_path=Path("data/raw/book.txt"),
        processed_path=Path("data/processed/book.txt"),
        expected_chunks=1,
    )
    raw_file = source.raw_file(tmp_path)
    raw_file.parent.mkdir(parents=True)
    raw_file.write_text(
        "preamble\n*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n\n"
        "  A   deterministic [citation needed] text.  \n"
        "*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\nfooter",
        encoding="utf-8",
    )

    first = preprocess_manifest((source,), tmp_path)[0].read_bytes()
    second = preprocess_manifest((source,), tmp_path)[0].read_bytes()

    assert first == second
    assert first.decode() == "A deterministic text."


def test_chunk_ids_are_stable_and_source_specific():
    source = PRIMARY_TEXT_MANIFEST[0]

    assert stable_chunk_id(source, 3) == stable_chunk_id(source, 3)
    assert stable_chunk_id(source, 3) != stable_chunk_id(source, 4)
    assert stable_chunk_id(source, 3) != stable_chunk_id(
        PRIMARY_TEXT_MANIFEST[1], 3
    )


def test_single_build_entrypoint_runs_preprocessing_before_sync(monkeypatch):
    import src.ingest.build_corpus as build

    calls = []
    monkeypatch.setattr(build, "preprocess_manifest", lambda: calls.append("preprocess"))
    monkeypatch.setattr(
        build,
        "synchronize_primary_corpus",
        lambda: calls.append("synchronize") or {"tocqueville": 394, "kant": 180},
    )

    assert build.build_corpus() == {"tocqueville": 394, "kant": 180}
    assert calls == ["preprocess", "synchronize"]


class FakeCollection:
    def __init__(self):
        self.records = {
            "legacy-random-id": {
                "document": "old",
                "metadata": {"source": "book.txt"},
            },
            "stale-managed-id": {
                "document": "stale",
                "metadata": {
                    "source": "renamed.txt",
                    "corpus_pipeline": "primary_texts_v1",
                },
            },
        }

    def get(self, include):
        return {
            "ids": list(self.records),
            "metadatas": [
                record["metadata"] for record in self.records.values()
            ],
        }

    def delete(self, ids):
        for record_id in ids:
            self.records.pop(record_id, None)

    def upsert(self, ids, documents, embeddings, metadatas):
        for record_id, document, metadata in zip(ids, documents, metadatas):
            self.records[record_id] = {
                "document": document,
                "metadata": metadata,
            }


def test_synchronization_replaces_stale_records_without_duplicates(
    monkeypatch, tmp_path
):
    import src.ingest.embed_and_upsert as pipeline

    source = CorpusSource(
        author="kant",
        raw_path=Path("unused.txt"),
        processed_path=Path("data/processed/book.txt"),
        expected_chunks=1,
    )
    processed = source.processed_file(tmp_path)
    processed.parent.mkdir(parents=True)
    processed.write_text("one short chunk", encoding="utf-8")
    collection = FakeCollection()

    monkeypatch.setattr(pipeline, "get_collection", lambda name: collection)
    monkeypatch.setattr(pipeline, "get_embedder", lambda: lambda texts: [[1.0]] * len(texts))
    monkeypatch.setattr(pipeline, "EXPECTED_AUTHOR_COUNTS", {})

    first = pipeline.synchronize_primary_corpus((source,), tmp_path)
    first_ids = set(collection.records)
    second = pipeline.synchronize_primary_corpus((source,), tmp_path)

    assert first == second == {"kant": 1}
    assert set(collection.records) == first_ids
    assert len(collection.records) == 1
    assert next(iter(collection.records)) == stable_chunk_id(source, 0)


def test_retrieve_handles_empty_collection_without_embedding(monkeypatch):
    import src.rag.retriever as retriever

    class EmptyCollection:
        def count(self):
            return 0

    monkeypatch.setattr(retriever, "get_collection", lambda name: EmptyCollection())
    monkeypatch.setattr(
        retriever,
        "embed_texts",
        lambda texts: pytest.fail("empty collections should not embed a query"),
    )

    assert retriever.retrieve("question", persona_key="kant") == []


def test_retrieve_uses_shared_query_embedding(monkeypatch):
    import src.rag.retriever as retriever

    class Collection:
        def count(self):
            return 1

        def query(self, **kwargs):
            assert kwargs["query_embeddings"] == [[0.25, 0.75]]
            assert "query_texts" not in kwargs
            return {
                "documents": [["passage"]],
                "metadatas": [[{"source": "book.txt"}]],
                "distances": [[0.1]],
            }

    monkeypatch.setattr(retriever, "get_collection", lambda name: Collection())
    monkeypatch.setattr(retriever, "embed_texts", lambda texts: [[0.25, 0.75]])

    assert retriever.retrieve("question", persona_key="kant", k=5) == [
        ("passage", {"source": "book.txt"}, 0.1)
    ]

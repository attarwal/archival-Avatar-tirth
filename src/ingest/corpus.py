"""Canonical manifest and deterministic helpers for the primary-text corpus."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Iterable

from src.config import settings


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CORPUS_PIPELINE = "primary_texts_v1"


@dataclass(frozen=True)
class CorpusSource:
    """A primary text tracked by the corpus build."""

    author: str
    raw_path: Path
    processed_path: Path
    expected_chunks: int

    @property
    def collection_name(self) -> str:
        return {
            "tocqueville": settings.coll_tocqueville,
            "kant": settings.coll_kant,
        }[self.author]

    @property
    def source_name(self) -> str:
        return self.processed_path.name

    def raw_file(self, root: Path = REPOSITORY_ROOT) -> Path:
        return root / self.raw_path

    def processed_file(self, root: Path = REPOSITORY_ROOT) -> Path:
        return root / self.processed_path


PRIMARY_TEXT_MANIFEST: tuple[CorpusSource, ...] = (
    CorpusSource(
        author="tocqueville",
        raw_path=Path("data/raw/Alexis_tocqueville/democracy_in_america.txt"),
        processed_path=Path("data/processed/tocqueville_democracy_in_america.txt"),
        expected_chunks=394,
    ),
    CorpusSource(
        author="kant",
        raw_path=Path(
            "data/raw/immanuel_Kant/"
            "Fundamental_Principles_of_the_Metaphysic_of_Morals.txt"
        ),
        processed_path=Path(
            "data/processed/"
            "kant_Fundamental_Principles_of_the_Metaphysic_of_Morals.txt"
        ),
        expected_chunks=66,
    ),
    CorpusSource(
        author="kant",
        raw_path=Path(
            "data/raw/immanuel_Kant/"
            "Perpetual_Peace_A_Philosophical_Essay.txt"
        ),
        processed_path=Path(
            "data/processed/kant_Perpetual_Peace_A_Philosophical_Essay.txt"
        ),
        expected_chunks=114,
    ),
)

EXPECTED_AUTHOR_COUNTS = {"tocqueville": 394, "kant": 180}


def stable_chunk_id(source: CorpusSource, chunk_index: int) -> str:
    """Return an ID stable across repeated builds of the same source."""

    identity = f"{CORPUS_PIPELINE}:{source.author}:{source.source_name}:{chunk_index}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def sources_for_author(
    author: str, manifest: Iterable[CorpusSource] = PRIMARY_TEXT_MANIFEST
) -> tuple[CorpusSource, ...]:
    return tuple(source for source in manifest if source.author == author)

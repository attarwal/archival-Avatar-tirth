"""Build the complete primary-text corpus with one reproducible command."""

from src.ingest.embed_and_upsert import synchronize_primary_corpus
from src.ingest.primary_text_ingest import preprocess_manifest


def build_corpus() -> dict[str, int]:
    """Preprocess, embed, and synchronize all tracked primary texts."""

    preprocess_manifest()
    counts = synchronize_primary_corpus()
    print(
        "Corpus build complete: "
        + ", ".join(f"{author}={count}" for author, count in counts.items())
    )
    return counts


def main() -> None:
    build_corpus()


if __name__ == "__main__":
    main()

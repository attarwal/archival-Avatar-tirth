"""Deterministically preprocess the primary-text corpus."""

import pathlib
import re

from src.ingest.corpus import PRIMARY_TEXT_MANIFEST, REPOSITORY_ROOT, CorpusSource
from src.utils.text import clean_wiki_text
from src.utils.io import read_text_file, write_text_file, ensure_directory


OUT_DIR = REPOSITORY_ROOT / "data/processed"


def strip_gutenberg_header_footer(text: str) -> str:
    """
    Remove Project Gutenberg header and footer.
    
    Args:
        text: Raw text with Gutenberg header/footer
        
    Returns:
        Cleaned text without header/footer
    """
    # Remove header (everything before "*** START OF THE PROJECT GUTENBERG")
    start_marker = "*** START OF THE PROJECT GUTENBERG"
    end_marker = "*** END OF THE PROJECT GUTENBERG"
    
    start_idx = text.find(start_marker)
    if start_idx != -1:
        # Find the actual content start (after the marker and some whitespace)
        content_start = text.find("\n\n", start_idx)
        if content_start != -1:
            text = text[content_start + 2:]
    
    # Remove footer (everything after "*** END OF THE PROJECT GUTENBERG")
    end_idx = text.find(end_marker)
    if end_idx != -1:
        text = text[:end_idx]
    
    return text.strip()


def extract_page_numbers(text: str) -> list[tuple[int, str]]:
    """
    Extract page number markers from text (if present).
    
    Args:
        text: Text to analyze
        
    Returns:
        List of (page_number, context) tuples
    """
    # Look for patterns like "Page 42" or "[42]" or page breaks
    page_patterns = [
        r'Page\s+(\d+)',
        r'\[(\d+)\]',
        r'^\s*(\d+)\s*$',  # Standalone page numbers
    ]
    
    pages = []
    lines = text.split('\n')
    for i, line in enumerate(lines):
        for pattern in page_patterns:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                page_num = int(match.group(1))
                # Get context (next few lines)
                context = '\n'.join(lines[i+1:i+4])
                pages.append((page_num, context))
                break
    
    return pages


def preprocess_text(raw_text: str) -> str:
    """Apply the canonical, deterministic primary-text cleanup."""

    cleaned_text = strip_gutenberg_header_footer(raw_text)
    cleaned_text = clean_wiki_text(cleaned_text)
    # Citation removal can expose adjacent spaces; normalize once more so the
    # byte output is stable regardless of source line wrapping.
    return " ".join(cleaned_text.split())


def process_primary_text(
    source_file: pathlib.Path,
    output_file: pathlib.Path,
    author: str
) -> None:
    """
    Process a primary text file: clean, strip headers, and save.
    
    Args:
        source_file: Path to source text file
        output_file: Path to output processed file
        author: Author name (for metadata)
    """
    print(f"Processing {source_file.name}...")
    
    # Read raw text
    raw_text = read_text_file(source_file)
    
    cleaned_text = preprocess_text(raw_text)
    
    # Save processed text
    write_text_file(output_file, cleaned_text)
    
    print(f"  ✓ Processed {len(cleaned_text)} characters")
    print(f"  ✓ Saved to {output_file}")


def preprocess_manifest(
    manifest: tuple[CorpusSource, ...] = PRIMARY_TEXT_MANIFEST,
    root: pathlib.Path = REPOSITORY_ROOT,
) -> list[pathlib.Path]:
    """Preprocess manifest entries in their declared order."""

    ensure_directory(root / "data/processed")
    outputs = []
    for source in manifest:
        raw_file = source.raw_file(root)
        if not raw_file.is_file():
            raise FileNotFoundError(f"Tracked corpus source is missing: {raw_file}")
        output_file = source.processed_file(root)
        process_primary_text(raw_file, output_file, source.author)
        outputs.append(output_file)
    return outputs


def main() -> None:
    """Process every explicitly tracked primary text."""

    preprocess_manifest()
    print("\n✓ Primary text ingestion complete!")


if __name__ == "__main__":
    main()


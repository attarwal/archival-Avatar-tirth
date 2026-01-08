"""Ingest and process primary texts for Tocqueville and Weber."""

import pathlib
import re
from src.utils.text import clean_wiki_text
from src.utils.io import read_text_file, write_text_file, ensure_directory


# Directory structure
TOCQUEVILLE_DIR = pathlib.Path("data/raw/tocqueville")
WEBER_DIR = pathlib.Path("data/raw/weber")
OUT_DIR = pathlib.Path("data/processed")
ensure_directory(OUT_DIR)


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
    
    # Strip Gutenberg headers/footers if present
    cleaned_text = strip_gutenberg_header_footer(raw_text)
    
    # Clean text (normalize whitespace, remove citation markers)
    cleaned_text = clean_wiki_text(cleaned_text)
    
    # Save processed text
    write_text_file(output_file, cleaned_text)
    
    print(f"  ✓ Processed {len(cleaned_text)} characters")
    print(f"  ✓ Saved to {output_file}")


def main():
    """Process all primary texts for Tocqueville and Weber."""
    
    # Process Tocqueville texts
    if TOCQUEVILLE_DIR.exists():
        for txt_file in TOCQUEVILLE_DIR.glob("*.txt"):
            output_name = f"tocqueville_{txt_file.stem}.txt"
            output_path = OUT_DIR / output_name
            process_primary_text(txt_file, output_path, "Tocqueville")
    
    # Process Weber texts
    if WEBER_DIR.exists():
        for txt_file in WEBER_DIR.glob("*.txt"):
            output_name = f"weber_{txt_file.stem}.txt"
            output_path = OUT_DIR / output_name
            process_primary_text(txt_file, output_path, "Weber")
    
    print("\n✓ Primary text ingestion complete!")


if __name__ == "__main__":
    main()


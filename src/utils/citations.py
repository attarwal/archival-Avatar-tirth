"""Citation formatting and metadata extraction utilities."""

from typing import Dict, List, Optional, Tuple


def format_citation(source: str, chunk: int, page: Optional[int] = None, section: Optional[str] = None) -> str:
    """
    Format a citation string from metadata.
    
    Args:
        source: Source document name
        chunk: Chunk index
        page: Page number (optional)
        section: Section name (optional)
        
    Returns:
        Formatted citation string
    """
    parts = [source]
    
    if page is not None:
        parts.append(f"p.{page}")
    
    if section:
        parts.append(f"§{section}")
    
    parts.append(f"chunk {chunk}")
    
    return ", ".join(parts)


def extract_citation_metadata(metadata: Dict) -> Tuple[str, int, Optional[int], Optional[str]]:
    """
    Extract citation components from metadata dictionary.
    
    Args:
        metadata: Metadata dictionary with source, chunk, and optional page/section
        
    Returns:
        Tuple of (source, chunk, page, section)
    """
    source = metadata.get("source", "unknown")
    chunk = metadata.get("chunk", 0)
    page = metadata.get("page")
    section = metadata.get("section")
    
    return source, chunk, page, section


def format_citations_list(hits: List[Tuple[str, Dict, float]], max_citations: int = 3) -> str:
    """
    Format a list of citations from retrieval hits.
    
    Args:
        hits: List of (document, metadata, distance) tuples
        max_citations: Maximum number of citations to include
        
    Returns:
        Semicolon-separated string of formatted citations
    """
    citations = []
    for doc, metadata, distance in hits[:max_citations]:
        source, chunk, page, section = extract_citation_metadata(metadata)
        citation = format_citation(source, chunk, page, section)
        citations.append(citation)
    
    return "; ".join(citations)


def parse_citation_string(citation: str) -> Dict[str, any]:
    """
    Parse a citation string back into components.
    
    Args:
        citation: Formatted citation string (e.g., "source.txt, p.42, chunk 0")
        
    Returns:
        Dictionary with source, chunk, page, section keys
    """
    parts = [p.strip() for p in citation.split(",")]
    
    result = {
        "source": parts[0] if parts else "unknown",
        "chunk": 0,
        "page": None,
        "section": None
    }
    
    for part in parts[1:]:
        if part.startswith("p."):
            try:
                result["page"] = int(part.replace("p.", "").strip())
            except ValueError:
                pass
        elif part.startswith("§"):
            result["section"] = part.replace("§", "").strip()
        elif part.startswith("chunk"):
            try:
                result["chunk"] = int(part.replace("chunk", "").strip())
            except ValueError:
                pass
    
    return result





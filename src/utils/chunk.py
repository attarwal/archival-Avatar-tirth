from typing import List, Dict


def semantic_chunks(text: str, max_tokens: int = 500) -> List[Dict]:
    # simple sentence-window splitter
    sents = [s.strip() for s in text.split(". ") if s.strip()]
    chunks, buf = [], []
    tok = 0
    for s in sents:
        l = len(s.split())
        if tok + l > max_tokens and buf:
            chunks.append({"text": ". ".join(buf)})
            buf, tok = [], 0
        buf.append(s)
        tok += l
    if buf:
        chunks.append({"text": ". ".join(buf)})
    return chunks


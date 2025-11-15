from typing import Literal
from src.rag.retriever import retrieve
from src.rag.prompts import AVATAR_SYSTEM_TEMPLATE, INSTRUCTOR_SYSTEM_TEMPLATE, ANSWER_FORMAT
from src.config import settings


def synthesize_answer(query: str, persona: dict | None, mode: Literal["avatar","instructor"]="avatar") -> dict:
    if mode == "avatar":
        hits = retrieve(query, settings.coll_avatars, k=6)
        sys = AVATAR_SYSTEM_TEMPLATE.format(
            name=persona["name"], core=persona["core"], source="{source}", chunk="{chunk}"
        )
    else:
        hits = retrieve(query, settings.coll_instructor, k=6)
        sys = INSTRUCTOR_SYSTEM_TEMPLATE.format(course=persona.get("course","the course"))

    # Simple extractive synthesis: concatenate top chunks
    context = "\n\n".join(h[0] for h in hits)
    citations = "; ".join(f'{h[1]["source"]}#{h[1]["chunk"]}' for h in hits[:3])
    # Here you would call your LLM; placeholder does extractive answer
    answer = context[:1200]  # naive; replace with LLM completion conditioned on sys + context + user query

    return {
        "system": sys,
        "context": context,
        "final": ANSWER_FORMAT.format(answer=answer, citations=citations),
        "hits": hits,
    }


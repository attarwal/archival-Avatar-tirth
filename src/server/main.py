from fastapi import FastAPI
from pydantic import BaseModel
from src.rag.answerer import synthesize_answer


app = FastAPI()


class AskPayload(BaseModel):
    query: str
    mode: str = "avatar"
    persona: dict = {"name":"Immanuel Kant","core":"deontological ethics and transcendental idealism","course":""}


@app.post("/ask")
def ask(p: AskPayload):
    res = synthesize_answer(p.query, p.persona, p.mode)  # replace with LLM call in synthesize
    return res


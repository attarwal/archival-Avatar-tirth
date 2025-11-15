import re


def clean_wiki_text(t: str) -> str:
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\[citation needed\]", "", t, flags=re.I)
    return t.strip()


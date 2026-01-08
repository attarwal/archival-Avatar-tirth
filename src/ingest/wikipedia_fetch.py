import json, pathlib
from src.utils.text import clean_wiki_text


# Assumes you will provide the raw Wikipedia wikitext or HTML in data/raw/wiki
# e.g., philosopher files named "Immanuel_Kant.txt", "Hannah_Arendt.txt"

DATA_DIR = pathlib.Path("data/raw/wiki")
OUT_DIR = pathlib.Path("data/processed")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def load_raw(slug: str) -> str:
    p = DATA_DIR / f"{slug}.txt"
    return p.read_text(encoding="utf-8")


def extract_plain_text(raw: str) -> str:
    # Expecting plain text (if HTML, add a strip HTML step)
    return clean_wiki_text(raw)


def main(slugs: list[str]):
    for slug in slugs:
        raw = load_raw(slug)
        txt = extract_plain_text(raw)
        (OUT_DIR / f"{slug}.txt").write_text(txt, encoding="utf-8")
        print(f"Processed {slug}")


if __name__ == "__main__":
    # Edit this list to your two philosophers
    main(["Immanuel_Kant", "Hannah_Arendt"])


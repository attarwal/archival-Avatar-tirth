from pydantic import BaseSettings


class Settings(BaseSettings):
    embeddings_provider: str = "local"
    openai_api_key: str | None = None
    sentence_transformer: str = "all-MiniLM-L6-v2"
    vector_db_path: str = "./vectordb"
    coll_avatars: str = "avatars"
    coll_instructor: str = "instructor"
    did_api_key: str | None = None
    did_base_url: str = "https://api.d-id.com"

    class Config:
        env_file = ".env"


settings = Settings()


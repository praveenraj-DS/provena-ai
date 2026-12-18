from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "Provena AI"
    app_env: str = "development"
    # The business the bot speaks for (shown to the model in its instructions).
    business_name: str = "our company"
    # Origins allowed to call the API from a browser (the UI).
    # In .env: CORS_ORIGINS=["http://localhost:5500","http://127.0.0.1:5500"]
    cors_origins: list[str] = ["http://localhost:5500", "http://127.0.0.1:5500"]

    # Security: one admin key protects source and lead admin routes.
    admin_api_key: SecretStr

    # LLM (Groq)
    groq_api_key: SecretStr
    model_name: str = "openai/gpt-oss-20b"
    temperature: float = 0.2
    request_timeout: float = 30.0
    max_retries: int = 3

    # Vector store (Pinecone)
    pinecone_api_key: SecretStr
    pinecone_index: str = "provena-chunks"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    pinecone_embed_model: str = "llama-text-embed-v2"

    # Retrieval for chat
    retrieval_top_k: int = 5
    # Chunks scoring below this cosine similarity are treated as unrelated;
    # if none pass, the bot answers "not found" without calling the LLM.
    # Kept low on purpose: the model itself says found=false when the answer
    # is not in the sources. (Measured on a resume: real questions 0.21+,
    # off-topic 0.07-0.17.) Override with RETRIEVAL_MIN_SCORE in .env.
    retrieval_min_score: float = 0.15

    # Database (MongoDB)
    mongo_uri: str
    mongo_db: str = "provena"


@lru_cache
def get_settings() -> Settings:
    return Settings()

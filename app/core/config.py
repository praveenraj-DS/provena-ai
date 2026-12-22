import json
from functools import lru_cache
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "Provena AI"
    app_env: str = "development"
    # The business the bot speaks for (shown to the model in its instructions).
    business_name: str = "our company"
    # Other websites allowed to call the API from a browser: the sites that
    # embed widget.js. The console is served by this API, so it needs no entry.
    # In .env: CORS_ORIGINS=["https://www.example.com"], or just the addresses
    # separated by commas.
    cors_origins: Annotated[list[str], NoDecode] = []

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
    # Also send the chunks around the best matches, so a question about a
    # section sees the whole section and not just the chunk with its heading.
    retrieval_expand_top: int = 2      # how many of the best matches to widen
    retrieval_expand_before: int = 1   # chunks before each of them
    retrieval_expand_after: int = 3    # chunks after each of them
    # Chunks scoring below this cosine similarity are treated as unrelated;
    # if none pass, the bot answers "not found" without calling the LLM.
    # Kept low on purpose: the model itself says found=false when the answer
    # is not in the sources. (Measured on a resume: real questions 0.21+,
    # off-topic 0.07-0.17.) Override with RETRIEVAL_MIN_SCORE in .env.
    retrieval_min_score: float = 0.15

    # Abuse limits (per client IP, per rolling minute)
    rate_limit_per_minute: int = 20   # POST /chat and POST /leads together
    admin_fails_per_minute: int = 10  # wrong admin keys before a 429 lockout
    # Behind a reverse proxy set TRUST_PROXY=true so the visitor IP comes from
    # CLIENT_IP_HEADER, a header the proxy overwrites on every request.
    # Never use X-Forwarded-For here: visitors can prepend fake entries to it.
    # Render (via Cloudflare) sets True-Client-IP; nginx commonly X-Real-IP.
    # Leave TRUST_PROXY false without a proxy: the header could be faked.
    trust_proxy: bool = False
    client_ip_header: str = "true-client-ip"

    # Database (MongoDB)
    mongo_uri: str
    mongo_db: str = "provena"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, v):
        if isinstance(v, str):
            v = json.loads(v) if v.strip().startswith("[") else v.split(",")
        # Browsers send origins without a trailing slash; one here never matches.
        return [o.strip().rstrip("/") for o in v if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

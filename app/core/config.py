import json
from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "Provena AI"
    app_env: str = "development"
    # The business the bot speaks for (shown to the model in its instructions).
    business_name: str = "our company"
    # Buttons shown before a visitor's first question, separated by "|".
    starter_questions: Annotated[list[str], NoDecode] = []
    # Other websites allowed to call the API from a browser: the sites that
    # embed widget.js. The console is served by this API, so it needs no entry.
    # In .env: CORS_ORIGINS=["https://www.example.com"], or just the addresses
    # separated by commas.
    cors_origins: Annotated[list[str], NoDecode] = []

    # Security: the admin key opens every admin route.
    admin_api_key: SecretStr
    # Google sign-in for the console (off while google_client_id is empty).
    # The client ID is public. Only admin_emails get in: Gmail or Google
    # Workspace addresses, separated by commas. Each person sees only their own
    # documents and leads. The first address shares the main account with the
    # admin key: keep it first, or its data shows up for whoever replaces it.
    google_client_id: str = ""
    admin_emails: Annotated[list[str], NoDecode] = []
    # Signs the console's session cookies: a long random value.
    session_secret: SecretStr = SecretStr("")

    # LLM (Groq)
    groq_api_key: SecretStr
    model_name: str = "openai/gpt-oss-20b"
    temperature: float = 0.2
    # The paid plan's US dollars per million tokens, for the estimated cost of a
    # chat (the free plan costs nothing). See https://console.groq.com/docs/models
    price_input_per_million: float = Field(default=0.17, ge=0)
    price_output_per_million: float = Field(default=0.36, ge=0)
    # What the plan allows, to show how much is used today. 0: no limit.
    groq_requests_per_day: int = Field(default=100, ge=0)
    request_timeout: float = 30.0
    max_retries: int = 3

    # Vector store (Pinecone)
    pinecone_api_key: SecretStr
    pinecone_index: str = "provena-chunks"
    # A separate space inside the index. Use another one (with another MONGO_DB)
    # to try things out without touching the live site's documents.
    pinecone_namespace: str = "default"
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

    # Knowledge graph (Neo4j); off while neo4j_uri is empty
    neo4j_uri: str = ""
    neo4j_username: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("")
    neo4j_database: str = ""  # empty: the server's default database
    # New documents get a graph by themselves until this many AI requests are
    # used in a day (UTC); the rest stay free for chat. 0 switches it off.
    graph_auto_requests_per_day: int = Field(default=30, ge=0)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, v):
        if isinstance(v, str):
            v = json.loads(v) if v.strip().startswith("[") else v.split(",")
        # Browsers send origins without a trailing slash; one here never matches.
        return [o.strip().rstrip("/") for o in v if o.strip()]

    @field_validator("starter_questions", mode="before")
    @classmethod
    def parse_starters(cls, v):
        if isinstance(v, str):
            v = json.loads(v) if v.strip().startswith("[") else v.split("|")
        return [" ".join(q.split()) for q in v if q.strip()][:4]  # more would hide the chat

    @field_validator("admin_emails", mode="before")
    @classmethod
    def parse_emails(cls, v):
        if isinstance(v, str):
            v = json.loads(v) if v.strip().startswith("[") else v.split(",")
        return [e.strip().lower() for e in v if e.strip()]

    @field_validator("session_secret")
    @classmethod
    def long_enough(cls, v: SecretStr) -> SecretStr:
        # Whoever guesses it can sign in as anyone.
        if 0 < len(v.get_secret_value()) < 32:
            raise ValueError("SESSION_SECRET must be at least 32 characters")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()

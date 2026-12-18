from functools import lru_cache
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Provena AI"
    app_env: str = "development"
    groq_api_key: SecretStr
    model_name: str = "openai/gpt-oss-20b"
    temperature: float = 0.2
    pinecone_api_key: SecretStr
    mongo_uri: str
    request_timeout: float = 30.0
    max_retries: int = 3

@lru_cache
def get_settings() -> Settings:
    return Settings()
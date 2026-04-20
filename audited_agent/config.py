from functools import lru_cache

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"

    app_host: str = "127.0.0.1"
    app_port: int = 8000

    max_model_turns: int = 10
    max_tool_calls: int = 5
    max_tool_retries: int = 2

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    load_dotenv()
    return Settings()

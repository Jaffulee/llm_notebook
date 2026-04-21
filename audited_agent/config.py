from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    llm_provider: str | None = None

    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"

    anthropic_api_key: str | None = None
    claude_model: str = "claude-sonnet-4-6"
    claude_max_tokens: int = 2048

    app_host: str = "127.0.0.1"
    app_port: int = 8000

    max_model_turns: int = 10
    max_tool_calls: int = 5
    max_tool_retries: int = 2
    max_consecutive_thinks: int = 2
    force_evidence: bool = False
    provider_max_retries: int = 2
    provider_retry_delay_seconds: float = 2.0
    env_source: str = ".env"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    external_env_file = os.getenv("LLM_NOTEBOOK_ENV_FILE")
    if external_env_file:
        load_dotenv(Path(external_env_file), override=True)
        settings = Settings()
        settings.env_source = external_env_file
        return settings
    else:
        load_dotenv()
    return Settings()

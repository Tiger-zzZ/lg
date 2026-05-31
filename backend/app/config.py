from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore"
    )

    research_provider: Literal["openai", "claude-code"] = "openai"
    openai_api_key: str = Field(default="", repr=False)
    openai_base_url: str | None = None
    openai_model: str = "gpt-4o-mini"
    database_url: str | None = Field(default=None, repr=False)
    workspace_dir: str = ".workspace"
    a2a_research_url: HttpUrl | None = None
    mcp_enabled: bool = False
    allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=Path(__file__).resolve().parents[1] / ".env")

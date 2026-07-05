"""Application settings loaded from environment variables."""
from __future__ import annotations

import os
from functools import lru_cache

from pydantic import BaseModel


class Settings(BaseModel):
    """Runtime configuration.

    All values can be overridden via environment variables so the same
    image runs identically in local, Docker and CI environments.
    """

    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "gemma3:4b")
    ollama_timeout_s: float = float(os.getenv("OLLAMA_TIMEOUT_S", "120"))

    # SEC requires a descriptive User-Agent with contact info.
    sec_user_agent: str = os.getenv(
        "SEC_USER_AGENT", "linqalpha-style-mcp-agent (contact@example.com)"
    )

    http_timeout_s: float = float(os.getenv("HTTP_TIMEOUT_S", "20"))
    trace_db_path: str = os.getenv("TRACE_DB_PATH", "traces.db")
    max_tool_retries: int = int(os.getenv("MAX_TOOL_RETRIES", "1"))


@lru_cache
def get_settings() -> Settings:
    return Settings()

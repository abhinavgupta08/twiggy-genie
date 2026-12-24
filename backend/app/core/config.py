"""Central application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # App
    app_env: str = "development"
    app_name: str = "Twiggy Genie API"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # Database (PostgreSQL)
    database_url: str = ""
    test_database_url: str = ""

    # Auth & Security
    token_pepper: str = "dev-insecure-change-me-in-production"
    access_token_expire_hours: int = Field(default=24, ge=1, le=720)
    eval_token_expire_hours: int = Field(default=6, ge=1, le=168)

    # Order confirmation & business rules
    confirmation_expiry_minutes: int = Field(default=10, ge=1, le=60)
    high_value_order_threshold_inr: float = Field(default=2000.0, gt=0)
    order_stage_interval_seconds: int = Field(default=20, ge=1, le=3600)
    cancellable_statuses: str = "PLACED,ACCEPTED"

    # MCP
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    mcp_request_timeout_seconds: int = Field(default=30, ge=5, le=120)

    # AI Agent (modular provider layer)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: int = Field(default=30, ge=5, le=120)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    agent_max_tool_steps: int = Field(default=8, ge=1, le=20)

    # Optional pricing for eval cost tracking (leave empty if unknown)
    llm_input_cost_per_1m_usd: Optional[float] = None
    llm_output_cost_per_1m_usd: Optional[float] = None

    @field_validator("llm_input_cost_per_1m_usd", "llm_output_cost_per_1m_usd", mode="before")
    @classmethod
    def _empty_str_to_none(cls, v):
        if v == "" or v is None:
            return None
        return float(v)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def cancellable_status_set(self) -> set[str]:
        return {s.strip().upper() for s in self.cancellable_statuses.split(",") if s.strip()}

    @property
    def normalized_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs to SQLAlchemy psycopg3 dialect."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()

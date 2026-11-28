from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Validated runtime configuration loaded once from ``AI_service/.env``."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Man To Man Recruitment Agent"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    # Dùng tên biến riêng của ứng dụng. Biến DEBUG quá chung và có thể được
    # Jupyter/IDE đặt thành các chuỗi như "release", khiến Pydantic lỗi bool.
    debug: bool = Field(default=False, validation_alias="APP_DEBUG")
    app_auth_secret: str = Field(validation_alias="APP_AUTH_SECRET")
    auth_session_hours: int = 12

    llm_provider: Literal["gemini", "mirai"] = "gemini"
    google_api_key: str = Field(
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY")
    )
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    mirai_api_key: str | None = Field(default=None, validation_alias="MIRAI_API_KEY")
    mirai_base_url: str = "https://api.miraiapi.com/v1"
    mirai_model: str = "claude-opus-4.8"

    supabase_url: str
    supabase_service_role_key: str

    google_oauth_client_id: str | None = None
    google_oauth_client_secret: str | None = None
    consultant_notification_email: str | None = None
    facebook_verify_token: str | None = None
    facebook_page_access_token: str | None = None
    facebook_app_secret: str | None = None
    facebook_graph_api_version: str = "v23.0"

    knowledge_dir: Path = PROJECT_ROOT.parent / "knowledge"
    prompt_dir: Path = PROJECT_ROOT / "prompts"
    gmail_token_path: Path = PROJECT_ROOT / "gmail_token.json"
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_endpoint: str | None = None
    r2_bucket: str = "agent-recruiter"
    email_sync_batch_size: int = 10
    max_agent_steps: int = 8


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

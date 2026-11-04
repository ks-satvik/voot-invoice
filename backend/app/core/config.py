from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_name: str = "VOOT API"
    app_env: str = "development"
    secret_key: str = "development-only-change-me"
    database_url: str = "sqlite:///./voot.db"
    frontend_origin: str = "http://localhost:5173"
    max_upload_bytes: int = 10 * 1024 * 1024
    storage_provider: str = "local"
    local_storage_path: Path = Path("./data/documents")
    azure_storage_connection_string: str = ""
    blob_container: str = "documents"
    queue_name: str = "document-processing"
    extraction_provider: str = "fixture"
    azure_document_intelligence_endpoint: str = ""
    azure_document_intelligence_key: str = ""
    azure_document_intelligence_timeout_seconds: int = 90
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_deployment: str = ""
    azure_openai_timeout_seconds: int = 30
    validation_amount_tolerance: str = "0.01"
    validation_date_future_days: int = 30
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_minutes: int = 480
    queue_visibility_seconds: int = 120
    queue_max_backoff_seconds: int = 120
    login_rate_limit_per_minute: int = 10
    join_rate_limit_per_minute: int = 5
    upload_rate_limit_per_minute: int = 30
    bootstrap_admin_email: str = "admin@voot.example"
    bootstrap_admin_password: str = "ChangeMe123!"

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.app_env == "production":
            if self.secret_key == "development-only-change-me" or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be a non-default value of at least 32 characters")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("SameSite=None cookies require COOKIE_SECURE=true")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

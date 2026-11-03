from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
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
    access_token_minutes: int = 480
    bootstrap_admin_email: str = "admin@voot.example"
    bootstrap_admin_password: str = "ChangeMe123!"

    @field_validator("secret_key")
    @classmethod
    def production_secret_is_not_default(cls, value: str, info):
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()

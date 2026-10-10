from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BANKFLOW_", env_file=".env", extra="ignore")

    app_name: str = "BankFlow AI API"
    environment: str = "development"
    secret_key: str = _DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    database_url: str = "sqlite+aiosqlite:///./bankflow.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    upload_dir: str = "./storage/uploads"
    max_file_size_mb: int = 1024
    # Mandatory business rule, mirrored from the frontend (MAX_FILES_PER_BATCH = 5)
    max_files_per_batch: int = 5
    worker_concurrency: int = 4
    stage_delay_seconds: float = 0.0
    default_max_retries: int = 3

    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    gemini_timeout_seconds: int = Field(default=20, alias="GEMINI_TIMEOUT_SECONDS")

    seed_demo_users: bool = True
    demo_password: str = "bankflow123"

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key == _DEV_SECRET or len(self.secret_key) < 32:
                raise ValueError("BANKFLOW_SECRET_KEY must be set to a random value of 32+ characters in production")
            if self.seed_demo_users:
                raise ValueError("Disable BANKFLOW_SEED_DEMO_USERS in production")
        return self

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

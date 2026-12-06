"""Environment-driven application settings without hardcoded credentials."""

from functools import lru_cache
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="WealthOS", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    database_url: str = Field(
        default="sqlite:///./data/wealthos.db",
        alias="DATABASE_URL",
    )
    default_simulation_seed: int = Field(default=42, alias="DEFAULT_SIMULATION_SEED")
    default_client_count: int = Field(default=50, alias="DEFAULT_CLIENT_COUNT")
    default_simulation_months: int = Field(default=24, alias="DEFAULT_SIMULATION_MONTHS")
    transaction_cost_bps: int = Field(default=10, alias="TRANSACTION_COST_BPS")
    max_workers: int = Field(default=8, alias="MAX_WORKERS")
    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173",
        alias="CORS_ORIGINS",
    )
    api_auth_key: str = Field(default="", alias="API_AUTH_KEY")

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()

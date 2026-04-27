from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    app_name: str = "Astraea"
    environment: str = Field(default="development", alias="ASTRAEA_ENVIRONMENT")
    database_url: str = Field(
        default="postgresql+asyncpg://astraea:astraea@localhost:5432/astraea",
        alias="DATABASE_URL",
    )
    api_v1_prefix: str = "/api/v1"
    cors_origins_raw: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="ASTRAEA_CORS_ORIGINS",
    )

    camara_base_url: str = Field(
        default="https://dadosabertos.camara.leg.br/api/v2",
        alias="CAMARA_BASE_URL",
    )
    camara_files_base_url: str = Field(
        default="https://dadosabertos.camara.leg.br/arquivos",
        alias="CAMARA_FILES_BASE_URL",
    )
    camara_timeout_seconds: float = Field(default=30.0, alias="CAMARA_TIMEOUT_SECONDS")
    camara_max_retries: int = Field(default=3, alias="CAMARA_MAX_RETRIES")

    global_mean_similarity: float = Field(default=0.48, alias="ASTRAEA_GLOBAL_MEAN_SIMILARITY")
    bayesian_prior_strength: float = Field(default=4.0, alias="ASTRAEA_BAYESIAN_PRIOR_STRENGTH")
    mock_auth_enabled: bool = Field(default=True, alias="ASTRAEA_MOCK_AUTH_ENABLED")

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

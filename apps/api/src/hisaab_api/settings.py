from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://hisaab:hisaab@localhost:55432/hisaab"
    redis_url: str = "redis://localhost:6379/0"

    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "hisaab-documents"
    s3_access_key: str = "hisaab"
    s3_secret_key: str = "hisaab-secret"

    max_upload_bytes: int = 10 * 1024 * 1024

    llm_provider: str = "openai"
    llm_api_key: str = ""  # empty: the provider SDK resolves credentials itself
    cheap_model: str = ""
    strong_model: str = ""
    max_daily_spend_usd: Decimal = Decimal("5.00")
    log_level: str = "INFO"
    prices_path: str = "config/prices.yaml"
    confidence_path: str = "config/confidence.yaml"
    escalation_threshold: Decimal = Decimal("0.8")  # fields below this go to the strong tier


@lru_cache
def get_settings() -> Settings:
    return Settings()

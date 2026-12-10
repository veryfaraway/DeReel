from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    telegram_bot_token: SecretStr
    telegram_chat_id: str

    log_level: str = "INFO"
    data_dir: str = "./data"
    storage_type: str = "json"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """환경변수/.env에서 Settings를 지연 로드해 캐싱한다."""
    return Settings()  # type: ignore[call-arg]
